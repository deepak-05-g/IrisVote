import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.iris_engine.processing import IrisProcessingError, decode_image
from app.models.iris_enrollment import IrisEnrollment
from app.schemas.iris_enrollment import IrisEnrollmentResponse
from app.services.iris_enrollments import (
    EncryptionNotConfigured,
    enroll_iris_image,
    wipe_plaintext_buffer,
)
from app.services.iris_matching import MatchingFailure, run_1n_matching

router = APIRouter(tags=["iris enrollment"])
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
SUPPORTED_CONTENT_TYPES = {"image/png", "image/jpeg"}


def _response(enrollment: IrisEnrollment) -> dict:
    return {
        "id": enrollment.id,
        "registration_id": enrollment.registration_id,
        "eye_side": enrollment.eye_side,
        "source": enrollment.source,
        "dataset_name": enrollment.dataset_name,
        "status": enrollment.status,
        "quality": json.loads(enrollment.quality_json) if enrollment.quality_json else None,
        "algorithm_version": enrollment.algorithm_version,
        "failure_code": enrollment.failure_code,
        "created_at": enrollment.created_at,
    }


async def _read_and_validate_upload(file: UploadFile) -> bytearray:
    if file.content_type not in SUPPORTED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Upload a PNG or JPEG image.")
    contents = bytearray(await file.read(MAX_UPLOAD_BYTES + 1))
    validated = False
    try:
        if len(contents) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Image must be 10 MB or smaller.")
        if file.content_type == "image/png" and not contents.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=422, detail="The uploaded content is not a PNG image.")
        if file.content_type == "image/jpeg" and not contents.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=422, detail="The uploaded content is not a JPEG image.")
        decoded = None
        try:
            decoded = decode_image(contents)
        except IrisProcessingError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        finally:
            if decoded is not None:
                decoded.fill(0)
        validated = True
        return contents
    finally:
        if not validated:
            wipe_plaintext_buffer(contents)


def _enroll(
    db: Session,
    registration_id: int,
    eye_side: str,
    contents: bytearray,
    source: str,
    dataset_name: str | None,
    subject_reference: str | None,
) -> dict:
    try:
        try:
            enrollment = enroll_iris_image(
                db,
                registration_id=registration_id,
                eye_side=eye_side,
                image_bytes=contents,
                source=source,
                dataset_name=dataset_name,
                subject_reference=subject_reference,
            )
        finally:
            wipe_plaintext_buffer(contents)
    except LookupError:
        raise HTTPException(status_code=404, detail="Registration was not found.") from None
    except EncryptionNotConfigured:
        raise HTTPException(
            status_code=503,
            detail="Iris template encryption is not configured on this server.",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Iris enrollment could not be saved.") from None

    if enrollment.status == "PROCESSED":
        saved_enrollment = jsonable_encoder(_response(enrollment))
        try:
            outcome = run_1n_matching(db, enrollment.id)
            if outcome.status == "MATCHING_FAILED":
                raise HTTPException(
                    status_code=503,
                    detail={
                        "message": (
                            "Iris enrollment was saved, but matching failed. "
                            "No new duplicate alert was created; an authorized reviewer "
                            "can inspect the status and retry if appropriate."
                        ),
                        "enrollment": saved_enrollment,
                    },
                )
            db.refresh(enrollment)
        except HTTPException:
            raise
        except (MatchingFailure, SQLAlchemyError):
            db.rollback()
            raise HTTPException(
                status_code=503,
                detail={
                    "message": (
                        "Iris enrollment was saved, but matching could not be completed. "
                        "No new duplicate alert was created; an authorized reviewer "
                        "can inspect the status and retry if appropriate."
                    ),
                    "enrollment": saved_enrollment,
                },
            ) from None
    response = _response(enrollment)
    if enrollment.status == "FAILED":
        messages = {
            "SEGMENTATION_FAILED": "Iris boundaries could not be segmented. Use a clear, centered research or consented test image.",
            "LOW_QUALITY": "Image contrast is too low for the processing pipeline.",
            "LOW_VALID_AREA": "Too much of the iris region is occluded or outside the image.",
            "FEATURE_EXTRACTION_FAILED": "Too few valid iris features could be extracted.",
        }
        raise HTTPException(
            status_code=422,
            detail={
                "message": messages.get(enrollment.failure_code, "Iris processing failed."),
                "enrollment": jsonable_encoder(response),
            },
        )
    return response


async def _process_uploaded_file(
    file: UploadFile,
    registration_id: int,
    eye_side: str,
    source: str,
    dataset_name: str | None,
    subject_reference: str | None,
    db: Session,
) -> dict:
    contents: bytearray | None = None
    try:
        if source == "research_dataset" and (
            dataset_name is None
            or subject_reference is None
            or not dataset_name.strip()
            or not subject_reference.strip()
        ):
            raise HTTPException(
                status_code=422,
                detail="Dataset name and subject reference must not be blank.",
            )
        contents = await _read_and_validate_upload(file)
    finally:
        await file.close()
    if contents is None:
        raise HTTPException(status_code=422, detail="Image upload could not be read.")
    try:
        return _enroll(
            db,
            registration_id,
            eye_side,
            contents,
            source,
            dataset_name,
            subject_reference,
        )
    finally:
        wipe_plaintext_buffer(contents)


@router.post(
    "/api/v1/registrations/{registration_id}/iris-enrollments",
    response_model=IrisEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_iris_enrollment(
    registration_id: int,
    eye_side: str = Form(..., pattern="^(left|right)$"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    return await _process_uploaded_file(
        file,
        registration_id,
        eye_side,
        "manual",
        None,
        None,
        db,
    )


@router.post(
    "/api/v1/research-datasets/import",
    response_model=IrisEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_research_iris_image(
    registration_id: int = Form(..., gt=0),
    eye_side: str = Form(..., pattern="^(left|right)$"),
    dataset_name: str = Form(..., min_length=2, max_length=120),
    subject_reference: str = Form(..., min_length=1, max_length=120),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    return await _process_uploaded_file(
        file,
        registration_id,
        eye_side,
        "research_dataset",
        dataset_name.strip(),
        subject_reference.strip(),
        db,
    )


@router.get(
    "/api/v1/registrations/{registration_id}/iris-enrollments",
    response_model=list[IrisEnrollmentResponse],
)
def list_iris_enrollments(
    registration_id: int,
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = (
        db.query(IrisEnrollment)
        .filter_by(registration_id=registration_id)
        .order_by(IrisEnrollment.id.desc())
        .all()
    )
    return [_response(row) for row in rows]


@router.get(
    "/api/v1/iris-enrollments/{enrollment_id}",
    response_model=IrisEnrollmentResponse,
)
def get_iris_enrollment_status(enrollment_id: int, db: Session = Depends(get_db)) -> dict:
    enrollment = db.get(IrisEnrollment, enrollment_id)
    if enrollment is None:
        raise HTTPException(status_code=404, detail="Iris enrollment was not found.")
    return _response(enrollment)
