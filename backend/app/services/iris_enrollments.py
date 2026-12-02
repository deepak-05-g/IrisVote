import json
import os

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app.iris_engine.processing import ALGORITHM_VERSION, IrisProcessingError, process_iris_image
from app.models.iris_enrollment import IrisEnrollment
from app.models.registration import Registration


class EncryptionNotConfigured(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = os.getenv("IRIS_TEMPLATE_ENCRYPTION_KEY")
    if not key:
        raise EncryptionNotConfigured("IRIS_TEMPLATE_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise EncryptionNotConfigured("IRIS_TEMPLATE_ENCRYPTION_KEY is invalid") from None


def enroll_iris_image(
    db: Session,
    registration_id: int,
    eye_side: str,
    image_bytes: bytes,
    source: str = "manual",
    dataset_name: str | None = None,
    subject_reference: str | None = None,
) -> IrisEnrollment:
    registration = db.get(Registration, registration_id)
    if registration is None:
        raise LookupError("Registration was not found")
    cipher = _fernet()
    enrollment = IrisEnrollment(
        registration_id=registration_id,
        eye_side=eye_side,
        source=source,
        dataset_name=dataset_name,
        subject_reference=subject_reference,
        status="PROCESSING",
        algorithm_version=ALGORITHM_VERSION,
    )
    db.add(enrollment)
    try:
        processed = process_iris_image(image_bytes)
        enrollment.template_ciphertext = cipher.encrypt(processed.template)
        enrollment.mask_ciphertext = cipher.encrypt(processed.mask)
        enrollment.template_width = processed.width
        enrollment.template_height = processed.height
        enrollment.quality_json = json.dumps(processed.quality, separators=(",", ":"))
        enrollment.status = "PROCESSED"
    except IrisProcessingError as error:
        enrollment.status = "FAILED"
        enrollment.failure_code = error.code
    db.commit()
    db.refresh(enrollment)
    return enrollment


def decrypt_enrollment_template(enrollment: IrisEnrollment) -> tuple[bytes, bytes]:
    cipher = _fernet()
    if enrollment.status != "PROCESSED" or not enrollment.template_ciphertext or not enrollment.mask_ciphertext:
        raise ValueError("Enrollment does not contain a processed template")
    try:
        return (
            cipher.decrypt(enrollment.template_ciphertext),
            cipher.decrypt(enrollment.mask_ciphertext),
        )
    except InvalidToken:
        raise ValueError("Stored iris template could not be decrypted") from None
