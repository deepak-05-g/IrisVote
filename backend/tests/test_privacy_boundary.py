import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from tempfile import SpooledTemporaryFile
from threading import BoundedSemaphore, Event

import cv2
import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from starlette import formparsers

from app.iris_engine import processing
from app.main import app
from app.middleware import MAX_REQUEST_BODY_BYTES
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import IrisMatchResult
from app.routes import biometric_work, iris_enrollments
from app.services import iris_matching
from tests.auth_helpers import auth_headers
from tests.iris_fixtures import synthetic_iris_png

INTAKE = "/api/v1/registrations"
UPLOAD = f"{INTAKE}/1/iris-enrollments"
RESEARCH = "/api/v1/research-datasets/import"
SETTINGS = "/api/v1/research-datasets/import-settings"
AUDIT = "/api/v1/biometric-deletion-events"


def upload(client, headers, image=None, mime="image/png", path=UPLOAD, side="left"):
    return client.post(
        path,
        headers=headers,
        data={"eye_side": side},
        files={"file": ("synthetic-fixture", synthetic_iris_png() if image is None else image, mime)},
    )


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", INTAKE, {}),
    ("POST", INTAKE, {"json": {"synthetic_voter_id": "IV-PRIV01"}}),
    ("GET", UPLOAD, {}),
    ("POST", UPLOAD, {"content": b"synthetic invalid form"}),
    ("GET", "/api/v1/iris-enrollments/1", {}),
    ("POST", RESEARCH, {"content": b"synthetic invalid form"}),
    ("GET", SETTINGS, {}),
    ("GET", AUDIT, {}),
    ("GET", f"{AUDIT}/1", {}),
    ("DELETE", "/api/v1/iris-enrollments/1/biometric-data", {"json": {"confirmation": "DELETE 1"}}),
])
def test_private_routes_require_authentication_and_reject_viewers(api_client, method, path, body):
    client, _ = api_client
    unauthenticated = client.request(method, path, **body)
    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["www-authenticate"] == "Bearer"
    assert client.request(method, path, headers=auth_headers(client, "viewer"), **body).status_code == 403


@pytest.mark.parametrize("username", ["admin", "reviewer"])
def test_intake_roles_share_the_local_synthetic_workflow(api_client, username):
    client, _ = api_client
    headers = auth_headers(client, username)
    created = client.post(INTAKE, headers=headers, json={"synthetic_voter_id": "IV-PRIV02"})
    assert created.status_code == 201
    listed = client.get(INTAKE, headers=headers)
    assert listed.status_code == 200
    assert all(set(row) == {"id", "synthetic_voter_id"} for row in listed.json())
    enrollment_list = f"{INTAKE}/{created.json()['id']}/iris-enrollments"
    enrolled = upload(client, headers, path=enrollment_list)
    assert enrolled.status_code == 201
    assert client.get(enrollment_list, headers=headers).json() == [enrolled.json()]
    detail = client.get(f"/api/v1/iris-enrollments/{enrolled.json()['id']}", headers=headers)
    assert detail.status_code == 200 and detail.json() == enrolled.json()
    assert client.get(f"{INTAKE}/9999/iris-enrollments", headers=headers).status_code == 404


def test_research_mode_is_admin_only_disabled_by_default_and_scoped(api_client, monkeypatch):
    client, session_factory = api_client
    admin = auth_headers(client, "admin")
    reviewer = auth_headers(client)
    assert client.get(SETTINGS, headers=admin).json() == {"dataset_name": None}
    assert upload(client, admin, path=RESEARCH).status_code == 403
    monkeypatch.setenv("IRISVOTE_RESEARCH_DATASET", "approved-fixtures")
    assert client.get(SETTINGS, headers=admin).json() == {"dataset_name": "approved-fixtures"}
    assert client.get(SETTINGS, headers=reviewer).status_code == 403
    assert upload(client, reviewer, path=RESEARCH).status_code == 403
    response = client.post(
        RESEARCH, headers=admin,
        data={"registration_id": "1", "eye_side": "right", "dataset_name": "different-set", "subject_reference": "R-0123456789ABCDEF"},
        files={"file": ("fixture.png", synthetic_iris_png(), "image/png")},
    )
    assert response.status_code == 403
    assert "different-set" not in response.text
    with session_factory() as db:
        assert db.query(IrisEnrollment).count() == 0


@pytest.mark.parametrize("format", ["png", "jpg"])
def test_dimension_limit_is_checked_before_native_decode(api_client, monkeypatch, format):
    client, _ = api_client
    success, image = cv2.imencode(f".{format}", np.zeros((128, 4097), dtype=np.uint8))
    assert success

    def unexpected_decode(*_args, **_kwargs):
        pytest.fail("Oversized image reached the native decoder")

    monkeypatch.setattr(processing.cv2, "imdecode", unexpected_decode)
    response = upload(client, auth_headers(client), image.tobytes(), "image/jpeg" if format == "jpg" else "image/png")
    assert response.status_code == 422
    assert "dimensions" in response.json()["detail"]


@pytest.mark.parametrize("format", ["png", "jpg"])
def test_synthetic_upload_is_decoded_once_and_spool_is_closed(api_client, monkeypatch, tmp_path, format):
    client, session_factory = api_client
    monkeypatch.chdir(tmp_path)
    created_files = []

    def track_spool(*args, **kwargs):
        file = SpooledTemporaryFile(*args, **kwargs, dir=tmp_path)
        created_files.append(file)
        return file

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", track_spool)
    monkeypatch.setattr(iris_enrollments.IrisMultipartParser, "spool_max_size", 1024)
    png = synthetic_iris_png()
    real_decode = cv2.imdecode
    image = png
    if format == "jpg":
        gray = real_decode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        success, encoded = cv2.imencode(".jpg", gray)
        assert success
        image = encoded.tobytes()
    decoded = []

    def track_decode(*args, **kwargs):
        result = real_decode(*args, **kwargs)
        decoded.append(result)
        return result

    monkeypatch.setattr(processing.cv2, "imdecode", track_decode)
    headers = auth_headers(client)
    mime = "image/jpeg" if format == "jpg" else "image/png"
    response = upload(client, headers, image, mime)
    assert response.status_code == 201
    assert len(decoded) == 1 and not np.any(decoded[0])
    assert upload(client, headers, image[:-12], mime).status_code == 422
    assert len(decoded) == 1
    assert len(created_files) == 2 and all(file.closed for file in created_files)
    assert not list(tmp_path.iterdir())
    with session_factory() as db:
        enrollment = db.query(IrisEnrollment).one()
        assert not {"raw_image", "file_path", "filename"}.intersection(enrollment.__table__.columns.keys())
        assert image not in enrollment.template_ciphertext
        assert image not in enrollment.mask_ciphertext


def test_multipart_fields_and_file_count_are_bounded(api_client):
    client, _ = api_client
    headers = auth_headers(client)
    fixture = ("fixture.png", synthetic_iris_png(), "image/png")
    assert client.post(UPLOAD, headers=headers, data={"eye_side": "left"}).status_code == 415
    assert upload(client, headers, side="l" * 257).status_code == 400
    assert client.post(UPLOAD, headers=headers, data={"eye_side": "left", "extra": "field"}, files={"file": fixture}).status_code == 400
    assert client.post(UPLOAD, headers=headers, data={"eye_side": "left"}, files=[("file", fixture), ("file", fixture)]).status_code == 400


def test_stream_cap_closes_partially_uploaded_spool(api_client, monkeypatch, tmp_path):
    client, _ = api_client
    created_files = []

    def track_spool(*args, **kwargs):
        file = SpooledTemporaryFile(*args, **kwargs, dir=tmp_path)
        created_files.append(file)
        return file

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", track_spool)
    headers = {**auth_headers(client), "Content-Type": "multipart/form-data; boundary=fixture"}

    async def stream():
        yield b'--fixture\r\nContent-Disposition: form-data; name="file"; filename="generated.png"\r\nContent-Type: image/png\r\n\r\n'
        for _ in range(MAX_REQUEST_BODY_BYTES // (1024 * 1024) + 1):
            yield b"x" * (1024 * 1024)

    async def send_request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as transport:
            return await transport.post(UPLOAD, headers=headers, content=stream())

    response = asyncio.run(send_request())
    assert response.status_code == 413 and response.headers["cache-control"] == "no-store"
    assert len(created_files) == 1 and created_files[0].closed
    assert not list(tmp_path.iterdir())


def test_upload_deadline_releases_capacity(api_client, monkeypatch):
    client, _ = api_client
    reviewer = auth_headers(client)
    headers = {**reviewer, "Content-Type": "multipart/form-data; boundary=fixture"}
    monkeypatch.setattr(iris_enrollments, "UPLOAD_READ_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr(biometric_work, "_slots", BoundedSemaphore(1))

    async def slowly_send_fixture():
        yield b'--fixture\r\nContent-Disposition: form-data; name="eye_side"\r\n\r\n'
        await asyncio.sleep(1)
        yield b"left\r\n--fixture--\r\n"

    async def send_request():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as transport:
            return await transport.post(UPLOAD, headers=headers, content=slowly_send_fixture())

    assert asyncio.run(send_request()).status_code == 408
    assert upload(client, reviewer).status_code == 201


def test_bounded_upload_does_not_block_health_or_accept_more_work(api_client, monkeypatch):
    client, _ = api_client
    headers = auth_headers(client)
    monkeypatch.setattr(biometric_work, "_slots", BoundedSemaphore(1))
    started, release = Event(), Event()
    original = processing.cv2.imdecode

    def blocking_decode(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(processing.cv2, "imdecode", blocking_decode)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(upload, client, headers)
        try:
            assert started.wait(3)
            assert client.get("/health/live").status_code == 200
            limited = upload(client, headers)
            assert limited.status_code == 429 and limited.headers.get("retry-after")
            assert client.post("/api/v1/iris-enrollments/1/match", headers=headers).status_code == 429
        finally:
            release.set()
        assert pending.result(timeout=5).status_code == 201


def test_gallery_limit_reports_saved_enrollment_without_partial_matches(api_client, monkeypatch):
    client, session_factory = api_client
    headers = auth_headers(client)
    assert upload(client, headers).status_code == 201
    monkeypatch.setattr(iris_matching, "MAX_MATCH_CANDIDATES", 1)
    for id in ("IV-LIMIT2", "IV-LIMIT3"):
        registration = client.post(INTAKE, headers=headers, json={"synthetic_voter_id": id})
        assert registration.status_code == 201
        response = upload(client, headers, path=f"{INTAKE}/{registration.json()['id']}/iris-enrollments")
    assert response.status_code == 503
    enrollment_id = response.json()["detail"]["enrollment"]["id"]
    status = client.get(f"/api/v1/iris-enrollments/{enrollment_id}/matching-status", headers=headers)
    assert status.json()["matching_failure_code"] == "GALLERY_LIMIT"
    with session_factory() as db:
        assert db.query(IrisMatchResult).filter_by(query_enrollment_id=enrollment_id).count() == 0


def test_errors_and_access_logs_omit_credentials_keys_and_request_data(api_client, monkeypatch, caplog):
    client, _ = api_client
    headers = auth_headers(client)
    private_values = (
        "synthetic-secret-field",
        "synthetic-private-payload",
        headers["Authorization"].removeprefix("Bearer "),
        os.environ["IRIS_TEMPLATE_ENCRYPTION_KEY"],
        os.environ["OFFICER_JWT_SECRET"],
    )
    injected_details = " ".join(private_values)

    def fail_decode(*args, **kwargs):
        raise cv2.error(injected_details)

    monkeypatch.setattr(processing.cv2, "imdecode", fail_decode)
    with caplog.at_level(logging.INFO):
        invalid = client.post(INTAKE, headers=headers, json={"synthetic_voter_id": "IV-PRIV01", private_values[0]: private_values[1]})
        upload_error = upload(client, headers)
        logging.getLogger("uvicorn.access").info("request with %s", injected_details)
    assert invalid.status_code == upload_error.status_code == 422
    for value in private_values:
        assert value not in invalid.text + upload_error.text + caplog.text


def test_deletion_removes_live_research_metadata_and_limits_archive(api_client, monkeypatch):
    client, session_factory = api_client
    monkeypatch.setenv("IRISVOTE_RESEARCH_DATASET", "approved-fixtures")
    admin = auth_headers(client, "admin")
    reviewer = auth_headers(client)
    response = client.post(
        RESEARCH, headers=admin,
        data={"registration_id": "1", "eye_side": "right", "dataset_name": "approved-fixtures", "subject_reference": "R-0123456789ABCDEF"},
        files={"file": ("fixture.png", synthetic_iris_png(), "image/png")},
    )
    assert response.status_code == 201
    enrollment_id = response.json()["id"]
    url = f"/api/v1/iris-enrollments/{enrollment_id}/biometric-data"
    confirm = {"confirmation": f"DELETE {enrollment_id}"}
    assert client.request("DELETE", url, json=confirm, headers=reviewer).status_code == 403
    result = client.request("DELETE", url, json=confirm, headers=admin)
    assert result.status_code == 200
    archive = client.get(f"{AUDIT}/{result.json()['id']}", headers=admin)
    assert archive.status_code == 200
    assert not {"subject_reference", "dataset_name", "template_ciphertext", "mask_ciphertext"}.intersection(archive.json())
    assert "R-0123456789ABCDEF" not in archive.text
    assert client.get(f"/api/v1/iris-enrollments/{enrollment_id}", headers=reviewer).status_code == 404
    assert client.get(UPLOAD, headers=reviewer).json() == []
    with session_factory() as db:
        assert db.get(IrisEnrollment, enrollment_id) is None
