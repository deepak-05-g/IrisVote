import json
import os

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.iris_engine.processing import (
    ALGORITHM_VERSION,
    TEMPLATE_FORMAT_VERSION,
    IrisProcessingError,
    decode_image,
    process_decoded_iris_image,
)
from app.models.iris_enrollment import IrisEnrollment
from app.models.registration import Registration


class EncryptionNotConfigured(RuntimeError):
    pass


def fernet_for_key(key: str) -> Fernet:
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise EncryptionNotConfigured("The Fernet encryption key is invalid.") from None


def get_template_cipher() -> Fernet:
    key = os.getenv("IRIS_TEMPLATE_ENCRYPTION_KEY")
    if not key:
        raise EncryptionNotConfigured("IRIS_TEMPLATE_ENCRYPTION_KEY is not configured")
    return fernet_for_key(key)


def wipe_plaintext_buffer(value: bytearray) -> None:
    value[:] = bytes(len(value))


def enroll_iris_image(
    db: Session,
    registration_id: int,
    eye_side: str,
    image_bytes: bytes | bytearray | memoryview,
    source: str = "manual",
    dataset_name: str | None = None,
    subject_reference: str | None = None,
) -> IrisEnrollment:
    registration = db.get(Registration, registration_id)
    if registration is None:
        raise LookupError("Registration was not found")
    cipher = get_template_cipher()
    enrollment = IrisEnrollment(
        registration_id=registration_id,
        eye_side=eye_side,
        source=source,
        dataset_name=dataset_name,
        subject_reference=subject_reference,
        status="PROCESSING",
        algorithm_version=ALGORITHM_VERSION,
        template_format_version=TEMPLATE_FORMAT_VERSION,
    )
    gray = decode_image(image_bytes)
    try:
        db.add(enrollment)
        processed = process_decoded_iris_image(gray)
        enrollment.template_ciphertext = cipher.encrypt(processed.template)
        enrollment.mask_ciphertext = cipher.encrypt(processed.mask)
        enrollment.template_width = processed.width
        enrollment.template_height = processed.height
        enrollment.algorithm_version = processed.algorithm_version
        enrollment.template_format_version = processed.template_format_version
        enrollment.quality_json = json.dumps(processed.quality, separators=(",", ":"))
        enrollment.status = "PROCESSED"
    except IrisProcessingError as error:
        enrollment.status = "FAILED"
        enrollment.failure_code = error.code
    finally:
        gray.fill(0)
    db.flush()
    return enrollment


def decrypt_enrollment_template(enrollment: IrisEnrollment) -> tuple[bytearray, bytearray]:
    cipher = get_template_cipher()
    if (
        enrollment.status != "PROCESSED"
        or enrollment.template_ciphertext is None
        or enrollment.mask_ciphertext is None
    ):
        raise ValueError("Enrollment does not contain a processed template")
    template: bytearray | None = None
    try:
        template = bytearray(cipher.decrypt(enrollment.template_ciphertext))
        mask = bytearray(cipher.decrypt(enrollment.mask_ciphertext))
    except InvalidToken:
        if template is not None:
            wipe_plaintext_buffer(template)
        raise ValueError("Stored iris template could not be decrypted") from None
    return template, mask


def reencrypt_enrollment_templates(db: Session, new_key: str) -> int:
    current_key = os.getenv("IRIS_TEMPLATE_ENCRYPTION_KEY")
    get_template_cipher()
    if new_key == current_key:
        raise EncryptionNotConfigured("The new encryption key must differ from the current key.")
    new_cipher = fernet_for_key(new_key)
    enrollments = db.scalars(
        select(IrisEnrollment)
        .where(
            or_(
                IrisEnrollment.template_ciphertext.is_not(None),
                IrisEnrollment.mask_ciphertext.is_not(None),
            )
        )
        .order_by(IrisEnrollment.id)
        .with_for_update()
    ).all()

    for enrollment in enrollments:
        if enrollment.template_ciphertext is None or enrollment.mask_ciphertext is None:
            raise ValueError("Stored iris encryption data is incomplete; rotation was cancelled.")
        template, mask = decrypt_enrollment_template(enrollment)
        try:
            template_ciphertext = new_cipher.encrypt(bytes(template))
            mask_ciphertext = new_cipher.encrypt(bytes(mask))
            verified_template = bytearray()
            verified_mask = bytearray()
            try:
                verified_template.extend(new_cipher.decrypt(template_ciphertext))
                verified_mask.extend(new_cipher.decrypt(mask_ciphertext))
                if (
                    verified_template != template
                    or verified_mask != mask
                ):
                    raise ValueError("New iris ciphertext failed verification; rotation was cancelled.")
            finally:
                wipe_plaintext_buffer(verified_template)
                wipe_plaintext_buffer(verified_mask)
            enrollment.template_ciphertext = template_ciphertext
            enrollment.mask_ciphertext = mask_ciphertext
        finally:
            wipe_plaintext_buffer(template)
            wipe_plaintext_buffer(mask)

    db.flush()
    return len(enrollments)
