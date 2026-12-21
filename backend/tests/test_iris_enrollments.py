import cv2
import numpy as np

from app.models.iris_enrollment import IrisEnrollment
from app.services.iris_enrollments import decrypt_enrollment_template
from tests.auth_helpers import auth_headers
from tests.iris_fixtures import pupil_missing_png, synthetic_iris_png


def test_left_and_right_eye_enrollment_persist_encrypted_templates(api_client) -> None:
    client, session_factory = api_client
    for side in ("left", "right"):
        response = client.post(
            "/api/v1/registrations/1/iris-enrollments",
            headers=auth_headers(client),
            data={"eye_side": side},
            files={"file": ("eye.png", synthetic_iris_png(), "image/png")},
        )
        assert response.status_code == 201
        assert response.json()["status"] == "PROCESSED"
        assert response.json()["eye_side"] == side
        assert "template" not in response.json()
        assert "mask" not in response.json()

    with session_factory() as db:
        rows = db.query(IrisEnrollment).order_by(IrisEnrollment.id).all()
        assert [row.eye_side for row in rows] == ["left", "right"]
        assert rows[0].template_ciphertext != rows[0].mask_ciphertext
        assert rows[0].template_ciphertext
        assert rows[0].mask_ciphertext
        assert rows[0].template_width == 256
        decoded_template, decoded_mask = decrypt_enrollment_template(rows[0])
        assert len(decoded_template) == 4096
        assert len(decoded_mask) == 4096
        assert rows[0].template_ciphertext != decoded_template


def test_rejects_unsupported_mime_and_invalid_registration(api_client) -> None:
    client, _ = api_client
    unsupported = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("eye.gif", synthetic_iris_png(), "image/gif")},
    )
    mismatched_signature = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("not-jpeg.jpg", synthetic_iris_png(), "image/jpeg")},
    )
    missing_registration = client.post(
        "/api/v1/registrations/999/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("eye.png", synthetic_iris_png(), "image/png")},
    )
    assert unsupported.status_code == 415
    assert mismatched_signature.status_code == 422
    assert missing_registration.status_code == 404


def test_rejects_invalid_eye_side(api_client) -> None:
    client, _ = api_client
    response = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "center"},
        files={"file": ("eye.png", synthetic_iris_png(), "image/png")},
    )
    assert response.status_code == 422


def test_failed_segmentation_is_recorded_without_template(api_client) -> None:
    client, session_factory = api_client
    response = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("no-pupil.png", pupil_missing_png(), "image/png")},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["enrollment"]["status"] == "FAILED"
    with session_factory() as db:
        row = db.query(IrisEnrollment).one()
        assert row.failure_code == "SEGMENTATION_FAILED"
        assert row.template_ciphertext is None


def test_research_dataset_import_persists_provenance_without_raw_image(api_client, monkeypatch) -> None:
    monkeypatch.setenv("IRISVOTE_RESEARCH_DATASET", "approved-fixtures")
    client, session_factory = api_client
    response = client.post(
        "/api/v1/research-datasets/import",
        headers=auth_headers(client, "admin"),
        data={
            "registration_id": "1",
            "eye_side": "right",
            "dataset_name": "approved-fixtures",
            "subject_reference": "R-0102030405060708",
        },
        files={"file": ("eye.png", synthetic_iris_png(), "image/png")},
    )
    assert response.status_code == 201
    assert response.json()["source"] == "research_dataset"
    assert "dataset_name" not in response.json()
    assert "subject_reference" not in response.json()
    with session_factory() as db:
        row = db.query(IrisEnrollment).one()
        assert row.status == "PROCESSED"
        assert row.dataset_name == "approved-fixtures"
        assert row.subject_reference == "R-0102030405060708"


def test_research_import_rejects_missing_registration_and_blank_metadata(api_client, monkeypatch) -> None:
    monkeypatch.setenv("IRISVOTE_RESEARCH_DATASET", "approved-fixtures")
    client, _ = api_client
    missing_registration = client.post(
        "/api/v1/research-datasets/import",
        headers=auth_headers(client, "admin"),
        data={
            "registration_id": "999",
            "eye_side": "left",
            "dataset_name": "approved-fixtures",
            "subject_reference": "R-0203040506070809",
        },
        files={"file": ("eye.png", synthetic_iris_png(), "image/png")},
    )
    blank_subject = client.post(
        "/api/v1/research-datasets/import",
        headers=auth_headers(client, "admin"),
        data={
            "registration_id": "1",
            "eye_side": "left",
            "dataset_name": "approved-fixtures",
            "subject_reference": "   ",
        },
        files={"file": ("eye.png", synthetic_iris_png(), "image/png")},
    )
    assert missing_registration.status_code == 404
    assert blank_subject.status_code == 422


def test_status_endpoints_never_return_biometric_payload(api_client) -> None:
    client, _ = api_client
    created = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("eye.png", synthetic_iris_png(), "image/png")},
    ).json()
    status_response = client.get(f"/api/v1/iris-enrollments/{created['id']}", headers=auth_headers(client))
    history_response = client.get("/api/v1/registrations/1/iris-enrollments", headers=auth_headers(client))
    assert status_response.status_code == 200
    assert history_response.status_code == 200
    for item in [status_response.json(), *history_response.json()]:
        assert "template_ciphertext" not in item
        assert "mask_ciphertext" not in item
        assert "template" not in item


def test_rejects_corrupted_and_too_small_uploads(api_client) -> None:
    client, _ = api_client
    corrupted = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("bad.png", b"broken", "image/png")},
    )
    success, small_image = cv2.imencode(".png", np.zeros((64, 64), dtype=np.uint8))
    assert success
    too_small = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("small.png", small_image.tobytes(), "image/png")},
    )
    assert corrupted.status_code == 422
    assert too_small.status_code == 422
