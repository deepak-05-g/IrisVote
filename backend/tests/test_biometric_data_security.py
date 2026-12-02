import asyncio
import base64
import os
from tempfile import SpooledTemporaryFile

import pytest
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app.models.biometric_audit import (
    BiometricDeletionAlertArchive,
    BiometricDeletionEvent,
    BiometricDeletionReviewArchive,
)
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, DuplicateAlertReview, IrisMatchResult
from app.models.registration import Registration
from app.routes.iris_enrollments import _process_uploaded_file
from app.services.iris_enrollments import (
    decrypt_enrollment_template,
    reencrypt_enrollment_templates,
    wipe_plaintext_buffer,
)
from tests.auth_helpers import auth_headers
from tests.iris_fixtures import synthetic_iris_png


def _upload(client, registration_id: int = 1, filename: str = "eye.png"):
    return client.post(
        f"/api/v1/registrations/{registration_id}/iris-enrollments",
        data={"eye_side": "left"},
        files={"file": (filename, synthetic_iris_png(), "image/png")},
    )


def test_stored_templates_are_authenticated_and_plaintext_is_not_returned(api_client) -> None:
    client, session_factory = api_client
    response = _upload(client)
    assert response.status_code == 201

    with session_factory() as db:
        enrollment = db.query(IrisEnrollment).one()
        template, mask = decrypt_enrollment_template(enrollment)
        try:
            cipher = Fernet(os.environ["IRIS_TEMPLATE_ENCRYPTION_KEY"].encode())
            assert enrollment.template_ciphertext != bytes(template)
            assert enrollment.mask_ciphertext != bytes(mask)
            assert cipher.decrypt(enrollment.template_ciphertext) == bytes(template)
        finally:
            wipe_plaintext_buffer(template)
            wipe_plaintext_buffer(mask)

    assert "template" not in response.json()
    assert "mask" not in response.json()
    assert "template_ciphertext" not in response.json()
    assert "mask_ciphertext" not in response.json()


def test_wrong_key_tampered_ciphertext_and_missing_iv_are_rejected(
    api_client,
    monkeypatch,
) -> None:
    client, session_factory = api_client
    response = _upload(client)
    assert response.status_code == 201
    with session_factory() as db:
        enrollment = db.query(IrisEnrollment).one()
        original_ciphertext = enrollment.template_ciphertext
        assert original_ciphertext is not None
        original_key = os.environ["IRIS_TEMPLATE_ENCRYPTION_KEY"]

        monkeypatch.setenv("IRIS_TEMPLATE_ENCRYPTION_KEY", Fernet.generate_key().decode())
        with pytest.raises(ValueError, match="could not be decrypted"):
            decrypt_enrollment_template(enrollment)

        monkeypatch.setenv("IRIS_TEMPLATE_ENCRYPTION_KEY", original_key)
        raw_token = bytearray(base64.urlsafe_b64decode(original_ciphertext))
        raw_token[-1] ^= 1
        enrollment.template_ciphertext = base64.urlsafe_b64encode(raw_token)
        with pytest.raises(ValueError, match="could not be decrypted"):
            decrypt_enrollment_template(enrollment)

        enrollment.template_ciphertext = base64.urlsafe_b64encode(
            base64.urlsafe_b64decode(original_ciphertext)[:24]
        )
        with pytest.raises(ValueError, match="could not be decrypted"):
            decrypt_enrollment_template(enrollment)


def test_missing_or_invalid_encryption_key_fails_upload_without_persisting(
    api_client,
    monkeypatch,
) -> None:
    client, session_factory = api_client
    monkeypatch.delenv("IRIS_TEMPLATE_ENCRYPTION_KEY")
    missing = _upload(client)
    monkeypatch.setenv("IRIS_TEMPLATE_ENCRYPTION_KEY", "not-a-fernet-key")
    invalid = _upload(client)

    assert missing.status_code == 503
    assert invalid.status_code == 503
    with session_factory() as db:
        assert db.query(IrisEnrollment).count() == 0


def test_uploaded_temporary_file_is_closed_on_validation_failure(api_client) -> None:
    _, session_factory = api_client
    upload_file = SpooledTemporaryFile()
    upload = UploadFile(
        file=upload_file,
        filename="../../untrusted.gif",
        headers=Headers({"content-type": "image/gif"}),
    )

    with session_factory() as db:
        with pytest.raises(HTTPException) as error:
            asyncio.run(
                _process_uploaded_file(
                    upload,
                    1,
                    "left",
                    "manual",
                    None,
                    None,
                    db,
                )
            )

    assert error.value.status_code == 415
    assert upload_file.closed


def test_oversized_upload_is_rejected(api_client) -> None:
    client, _ = api_client
    response = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        data={"eye_side": "left"},
        files={"file": ("large.png", b"x" * (10 * 1024 * 1024 + 1), "image/png")},
    )
    assert response.status_code == 413


def test_template_key_rotation_reencrypts_atomically(api_client, monkeypatch) -> None:
    client, session_factory = api_client
    first = _upload(client)
    second = _upload(client)
    assert first.status_code == 201
    assert second.status_code == 201
    old_key = os.environ["IRIS_TEMPLATE_ENCRYPTION_KEY"]
    new_key = Fernet.generate_key().decode()

    with session_factory() as db:
        original_ciphertexts = {
            row.id: row.template_ciphertext
            for row in db.query(IrisEnrollment).order_by(IrisEnrollment.id)
        }
    with session_factory.begin() as db:
        assert reencrypt_enrollment_templates(db, new_key) == 2
    with session_factory() as db:
        for enrollment in db.query(IrisEnrollment).order_by(IrisEnrollment.id):
            assert enrollment.template_ciphertext != original_ciphertexts[enrollment.id]
            with pytest.raises(InvalidToken):
                Fernet(old_key.encode()).decrypt(enrollment.template_ciphertext)
    monkeypatch.setenv("IRIS_TEMPLATE_ENCRYPTION_KEY", new_key)
    with session_factory() as db:
        for enrollment in db.query(IrisEnrollment).order_by(IrisEnrollment.id):
            template, mask = decrypt_enrollment_template(enrollment)
            try:
                assert len(template) == 4096
                assert len(mask) == 4096
            finally:
                wipe_plaintext_buffer(template)
                wipe_plaintext_buffer(mask)


def test_key_rotation_rolls_back_if_any_encrypted_row_is_corrupt(api_client) -> None:
    client, session_factory = api_client
    assert _upload(client).status_code == 201
    assert _upload(client).status_code == 201
    new_key = Fernet.generate_key().decode()
    with session_factory() as db:
        rows = db.query(IrisEnrollment).order_by(IrisEnrollment.id).all()
        original_ciphertext = rows[0].template_ciphertext
        rows[1].mask_ciphertext = b"corrupted"
        db.commit()

    with pytest.raises(ValueError, match="could not be decrypted"):
        with session_factory.begin() as db:
            reencrypt_enrollment_templates(db, new_key)
    with session_factory() as db:
        row = db.query(IrisEnrollment).filter_by(id=1).one()
        assert row.template_ciphertext == original_ciphertext


def test_admin_deletion_preserves_registration_and_review_audit(api_client) -> None:
    client, session_factory = api_client
    existing_enrollment = _upload(client)
    assert existing_enrollment.status_code == 201
    candidate_registration = client.post(
        "/api/v1/registrations",
        json={
            "synthetic_voter_id": "IV-TEST02",
            "full_name": "Second Synthetic Voter",
            "date_of_birth": "1991-02-03",
            "address": "Synthetic test address",
            "contact_number": None,
        },
    )
    assert candidate_registration.status_code == 201
    registration_id = candidate_registration.json()["id"]
    candidate_enrollment = _upload(client, registration_id)
    assert candidate_enrollment.status_code == 201
    enrollment_id = candidate_enrollment.json()["id"]
    alerts = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client))
    assert alerts.status_code == 200
    assert len(alerts.json()) == 1
    alert_id = alerts.json()[0]["id"]
    reviewed = client.patch(
        f"/api/v1/duplicate-alerts/{alert_id}/review",
        headers=auth_headers(client, "reviewer"),
        json={
            "status": "UNDER_REVIEW",
            "expected_status": "PENDING_REVIEW",
            "note": "Synthetic investigation record retained for audit.",
        },
    )
    assert reviewed.status_code == 200

    forbidden = client.request(
        "DELETE",
        f"/api/v1/iris-enrollments/{enrollment_id}/biometric-data",
        headers=auth_headers(client, "viewer"),
        json={"confirmation": f"DELETE {enrollment_id}"},
    )
    wrong_confirmation = client.request(
        "DELETE",
        f"/api/v1/iris-enrollments/{enrollment_id}/biometric-data",
        headers=auth_headers(client, "admin"),
        json={"confirmation": "DELETE"},
    )
    assert forbidden.status_code == 403
    assert wrong_confirmation.status_code == 422

    deleted = client.request(
        "DELETE",
        f"/api/v1/iris-enrollments/{enrollment_id}/biometric-data",
        headers=auth_headers(client, "admin"),
        json={"confirmation": f"DELETE {enrollment_id}"},
    )
    assert deleted.status_code == 200
    deletion = deleted.json()
    assert deletion["enrollment_reference"] == enrollment_id
    assert deletion["registration_reference"] == registration_id
    assert deletion["officer_id"] == "00000000-0000-4000-8000-000000000001"
    assert deletion["officer_name"] == "Test Administrator"
    assert deletion["affected_alert_count"] == 1
    assert deletion["preserved_review_count"] == 1
    assert not {
        "template",
        "mask",
        "template_ciphertext",
        "mask_ciphertext",
        "score",
        "threshold",
    }.intersection(deletion)

    detail = client.get(
        f"/api/v1/biometric-deletion-events/{deletion['id']}",
        headers=auth_headers(client, "admin"),
    )
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["affected_alerts"][0]["alert_reference"] == alert_id
    assert detail_body["affected_alerts"][0]["status"] == "UNDER_REVIEW"
    assert detail_body["preserved_reviews"][0]["note"] == (
        "Synthetic investigation record retained for audit."
    )
    assert detail_body["preserved_reviews"][0]["reviewer_id"] == (
        "00000000-0000-4000-8000-000000000002"
    )
    assert "score" not in detail_body["affected_alerts"][0]
    assert "template_ciphertext" not in str(detail_body)

    with session_factory() as db:
        assert db.get(Registration, 1) is not None
        assert db.get(Registration, registration_id) is not None
        assert db.get(IrisEnrollment, enrollment_id) is None
        assert db.query(IrisEnrollment).count() == 1
        assert db.query(IrisMatchResult).count() == 0
        assert db.query(DuplicateAlert).count() == 0
        assert db.query(DuplicateAlertReview).count() == 0
        assert db.query(BiometricDeletionEvent).count() == 1
        assert db.query(BiometricDeletionAlertArchive).count() == 1
        assert db.query(BiometricDeletionReviewArchive).count() == 1


def test_deletion_is_repeat_safe_and_admin_only_audit(api_client) -> None:
    client, session_factory = api_client
    enrollment = _upload(client)
    assert enrollment.status_code == 201
    enrollment_id = enrollment.json()["id"]
    path = f"/api/v1/iris-enrollments/{enrollment_id}/biometric-data"
    first = client.request(
        "DELETE",
        path,
        headers=auth_headers(client, "admin"),
        json={"confirmation": f"DELETE {enrollment_id}"},
    )
    repeated = client.request(
        "DELETE",
        path,
        headers=auth_headers(client, "admin"),
        json={"confirmation": f"DELETE {enrollment_id}"},
    )
    viewer_audit = client.get(
        "/api/v1/biometric-deletion-events",
        headers=auth_headers(client, "viewer"),
    )
    admin_audit = client.get(
        "/api/v1/biometric-deletion-events",
        headers=auth_headers(client, "admin"),
    )

    assert first.status_code == 200
    assert repeated.status_code == 404
    assert viewer_audit.status_code == 403
    assert admin_audit.status_code == 200
    assert len(admin_audit.json()) == 1
    with session_factory() as db:
        assert db.query(Registration).count() == 1
        assert db.query(BiometricDeletionEvent).count() == 1


def test_deleting_candidate_enrollment_removes_the_related_alert(api_client) -> None:
    client, session_factory = api_client
    query_enrollment = _upload(client)
    candidate_registration = client.post(
        "/api/v1/registrations",
        json={
            "synthetic_voter_id": "IV-TEST03",
            "full_name": "Third Synthetic Voter",
            "date_of_birth": "1992-03-04",
            "address": "Synthetic test address",
            "contact_number": None,
        },
    )
    assert query_enrollment.status_code == 201
    assert candidate_registration.status_code == 201
    candidate_registration_id = candidate_registration.json()["id"]
    candidate_enrollment = _upload(client, candidate_registration_id)
    assert candidate_enrollment.status_code == 201
    candidate_enrollment_id = candidate_enrollment.json()["id"]
    alerts = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client))
    assert len(alerts.json()) == 1

    deleted = client.request(
        "DELETE",
        f"/api/v1/iris-enrollments/{candidate_enrollment_id}/biometric-data",
        headers=auth_headers(client, "admin"),
        json={"confirmation": f"DELETE {candidate_enrollment_id}"},
    )
    assert deleted.status_code == 200
    assert deleted.json()["affected_alert_count"] == 1

    with session_factory() as db:
        assert db.get(Registration, 1) is not None
        assert db.get(Registration, candidate_registration_id) is not None
        assert db.query(IrisEnrollment).count() == 1
        assert db.query(IrisMatchResult).count() == 0
        assert db.query(DuplicateAlert).count() == 0
        assert db.query(BiometricDeletionReviewArchive).count() == 0
