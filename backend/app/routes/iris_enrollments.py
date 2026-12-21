import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from app.auth import AdminOfficer, IntakeOfficer, lock_officer_write
from app.config import get_research_dataset
from app.database.session import get_db
from app.iris_engine.image_headers import JPEG_SIGNATURE, PNG_SIGNATURE
from app.iris_engine.processing import IrisProcessingError
from app.models.iris_enrollment import IrisEnrollment
from app.models.officer import Officer
from app.models.registration import Registration
from app.routes.biometric_work import biometric_work_slot
from app.schemas.iris_enrollment import (
    MAX_REGISTRATION_ID,
    IrisEnrollmentResponse,
    IrisUploadFields,
    ResearchImportFields,
    ResearchImportSettings,
)
from app.services.iris_enrollments import (
    EncryptionNotConfigured,
    enroll_iris_image,
    wipe_plaintext_buffer,
)
from app.services.iris_matching import MatchingFailure, run_1n_matching

router = APIRouter(tags=["iris enrollment"])
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_FORM_FIELD_BYTES = 256
UPLOAD_READ_TIMEOUT_SECONDS = 15
IMAGE_SIGNATURES = {"image/png": PNG_SIGNATURE, "image/jpeg": JPEG_SIGNATURE}
RegistrationId = Annotated[int, Path(ge=1, le=MAX_REGISTRATION_ID)]


class IrisMultipartParser(MultiPartParser):
    complete = False

    def on_end(self) -> None:
        self.complete = True

    async def parse(self) -> FormData:
        try:
            return await super().parse()
        except BaseException:
            for file in self._files_to_close_on_error:
                file.close()
            raise


def _multipart_docs(fields: type[IrisUploadFields]) -> dict:
    schema = fields.model_json_schema()
    schema["properties"]["file"] = {"type": "string", "format": "binary"}
    schema["required"].append("file")
    schema.pop("title", None)
    return {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": schema}}}}


def _response(enrollment: IrisEnrollment) -> dict:
    return {
        "id": enrollment.id,
        "registration_id": enrollment.registration_id,
        "eye_side": enrollment.eye_side,
        "source": enrollment.source,
        "status": enrollment.status,
        "quality": json.loads(enrollment.quality_json) if enrollment.quality_json else None,
        "algorithm_version": enrollment.algorithm_version,
        "template_format_version": enrollment.template_format_version,
        "failure_code": enrollment.failure_code,
        "created_at": enrollment.created_at,
    }


async def _read_and_validate_upload(file: UploadFile) -> bytearray:
    signature = IMAGE_SIGNATURES.get(file.content_type)
    if signature is None:
        raise HTTPException(status_code=415, detail="Upload a PNG or JPEG image.")
    if file.size is not None and file.size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Image must be 10 MB or smaller.")
    contents = bytearray(await file.read(MAX_UPLOAD_BYTES + 1))
    validated = False
    try:
        if len(contents) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Image must be 10 MB or smaller.")
        if not contents.startswith(signature):
            raise HTTPException(status_code=422, detail="The image does not match its declared format.")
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
    officer: Officer | None = None,
) -> dict:
    try:
        try:
            if officer is not None:
                lock_officer_write(db, officer)
            enrollment = enroll_iris_image(
                db,
                registration_id=registration_id,
                eye_side=eye_side,
                image_bytes=contents,
                source=source,
                dataset_name=dataset_name,
                subject_reference=subject_reference,
            )
            enrollment_id = enrollment.id
            response = _response(enrollment)
            db.commit()
        finally:
            wipe_plaintext_buffer(contents)
    except LookupError:
        raise HTTPException(status_code=404, detail="Registration was not found.") from None
    except IrisProcessingError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except EncryptionNotConfigured:
        raise HTTPException(
            status_code=503,
            detail="Iris template encryption is not configured on this server.",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Iris enrollment could not be saved.") from None

    if response["status"] == "PROCESSED":
        saved_enrollment = jsonable_encoder(response)
        try:
            outcome = run_1n_matching(db, enrollment_id)
            db.commit()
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
        except HTTPException:
            raise
        except LookupError:
            db.rollback()
            raise HTTPException(status_code=409, detail="The enrollment was removed before matching finished.") from None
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
    if response["status"] == "FAILED":
        messages = {
            "SEGMENTATION_FAILED": "Iris boundaries could not be segmented. Use a clear, centered research or consented test image.",
            "LOW_QUALITY": "Image contrast is too low for the processing pipeline.",
            "LOW_VALID_AREA": "Too much of the iris region is occluded or outside the image.",
            "FEATURE_EXTRACTION_FAILED": "Too few valid iris features could be extracted.",
        }
        raise HTTPException(
            status_code=422,
            detail={
                "message": messages.get(response["failure_code"], "Iris processing failed."),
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
    officer: Officer | None = None,
) -> dict:
    contents: bytearray | None = None
    try:
        try:
            contents = await _read_and_validate_upload(file)
        finally:
            await file.close()
        return await run_in_threadpool(
            _enroll,
            db,
            registration_id,
            eye_side,
            contents,
            source,
            dataset_name,
            subject_reference,
            officer,
        )
    finally:
        if contents is not None:
            wipe_plaintext_buffer(contents)


async def _accept_upload(
    request: Request, db: Session, registration_id: int | None, officer: Officer,
    approved_dataset: str | None = None,
) -> dict:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "multipart/form-data":
        raise HTTPException(status_code=415, detail="Use a multipart image upload.")

    fields_type = ResearchImportFields if approved_dataset else IrisUploadFields
    parser = IrisMultipartParser(
        request.headers,
        request.stream(),
        max_files=1,
        max_fields=len(fields_type.model_fields),
        max_part_size=MAX_FORM_FIELD_BYTES,
    )
    with biometric_work_slot():
        try:
            async with asyncio.timeout(UPLOAD_READ_TIMEOUT_SECONDS):
                form = await parser.parse()
        except (MultiPartException, ClientDisconnect):
            raise HTTPException(status_code=400, detail="The multipart image upload is invalid.") from None
        except TimeoutError:
            raise HTTPException(status_code=408, detail="The image upload took too long.") from None

        try:
            if not parser.complete:
                raise HTTPException(status_code=400, detail="The multipart image upload is incomplete.")
            parts = form.multi_items()
            file = form.get("file")
            if not isinstance(file, UploadFile) or len(parts) != len(form):
                raise HTTPException(status_code=422, detail="Provide one image file and the required form fields.")
            fields = {name: value for name, value in parts if name != "file"}
            try:
                upload = fields_type.model_validate(fields)
            except ValidationError:
                raise HTTPException(status_code=422, detail="One or more image upload fields are invalid.") from None

            if isinstance(upload, ResearchImportFields):
                if upload.dataset_name != approved_dataset:
                    raise HTTPException(status_code=403, detail="This research dataset is not approved for import.")
                return await _process_uploaded_file(
                    file, upload.registration_id, upload.eye_side, "research_dataset",
                    approved_dataset, upload.subject_reference, db, officer,
                )
            assert registration_id is not None
            return await _process_uploaded_file(file, registration_id, upload.eye_side, "manual", None, None, db, officer)
        finally:
            await form.close()


@router.post(
    "/api/v1/registrations/{registration_id}/iris-enrollments",
    response_model=IrisEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_multipart_docs(IrisUploadFields),
)
async def upload_iris_enrollment(
    request: Request,
    registration_id: RegistrationId,
    officer: IntakeOfficer,
    db: Session = Depends(get_db),
) -> dict:
    return await _accept_upload(request, db, registration_id, officer)


@router.get("/api/v1/research-datasets/import-settings", response_model=ResearchImportSettings)
def research_import_settings(_officer: AdminOfficer) -> ResearchImportSettings:
    return ResearchImportSettings(dataset_name=get_research_dataset())


@router.post(
    "/api/v1/research-datasets/import",
    response_model=IrisEnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
    openapi_extra=_multipart_docs(ResearchImportFields),
)
async def import_research_iris_image(
    request: Request,
    officer: AdminOfficer,
    db: Session = Depends(get_db),
) -> dict:
    approved_dataset = get_research_dataset()
    if approved_dataset is None:
        raise HTTPException(status_code=403, detail="Research dataset import is disabled.")
    return await _accept_upload(request, db, None, officer, approved_dataset)


@router.get(
    "/api/v1/registrations/{registration_id}/iris-enrollments",
    response_model=list[IrisEnrollmentResponse],
)
def list_iris_enrollments(
    registration_id: RegistrationId,
    _officer: IntakeOfficer,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
    before_id: int | None = Query(default=None, ge=1, le=MAX_REGISTRATION_ID),
) -> list[dict]:
    if db.get(Registration, registration_id) is None:
        raise HTTPException(status_code=404, detail="Registration was not found.")
    query = db.query(IrisEnrollment).filter_by(registration_id=registration_id)
    if before_id is not None:
        query = query.filter(IrisEnrollment.id < before_id)
    rows = query.order_by(IrisEnrollment.id.desc()).limit(limit).all()
    return [_response(row) for row in rows]


@router.get(
    "/api/v1/iris-enrollments/{enrollment_id}",
    response_model=IrisEnrollmentResponse,
)
def get_iris_enrollment_status(
    enrollment_id: RegistrationId, _officer: IntakeOfficer, db: Session = Depends(get_db)
) -> dict:
    enrollment = db.get(IrisEnrollment, enrollment_id)
    if enrollment is None:
        raise HTTPException(status_code=404, detail="Iris enrollment was not found.")
    return _response(enrollment)
