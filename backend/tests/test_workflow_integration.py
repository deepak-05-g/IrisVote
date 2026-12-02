from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.main import app
from app.models.biometric_audit import BiometricDeletionEvent, BiometricDeletionReviewArchive
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, IrisMatchResult
from app.models.registration import Registration
from app.routes import iris_enrollments as iris_enrollment_routes
from tests.auth_helpers import auth_headers
from tests.iris_fixtures import synthetic_iris_png


def _register(client, voter_id: str) -> int:
    response = client.post(
        "/api/v1/registrations",
        json={
            "synthetic_voter_id": voter_id,
            "full_name": "Synthetic Integration Voter",
            "date_of_birth": "1990-04-12",
            "address": "Synthetic integration test address",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _enroll(client, registration_id: int) -> dict:
    response = client.post(
        f"/api/v1/registrations/{registration_id}/iris-enrollments",
        data={"eye_side": "left"},
        files={"file": ("synthetic-eye.png", synthetic_iris_png(), "image/png")},
    )
    assert response.status_code == 201
    return response.json()


def test_registration_enrollment_matching_review_and_deletion_workflow(api_client) -> None:
    client, session_factory = api_client
    candidate_registration_id = _register(client, "IV-E2E001")
    candidate_enrollment = _enroll(client, candidate_registration_id)
    query_registration_id = _register(client, "IV-E2E002")
    query_enrollment = _enroll(client, query_registration_id)

    match_status = client.get(
        f"/api/v1/iris-enrollments/{query_enrollment['id']}/matching-status",
        headers=auth_headers(client, "reviewer"),
    )
    alerts = client.get(
        "/api/v1/duplicate-alerts",
        headers=auth_headers(client, "reviewer"),
    )
    assert match_status.status_code == 200
    assert match_status.json()["matching_status"] == "MATCHED_REVIEW_REQUIRED"
    assert len(alerts.json()) == 1
    alert = alerts.json()[0]
    assert alert["enrollment_id"] == query_enrollment["id"]
    assert alert["candidate_enrollment_id"] == candidate_enrollment["id"]
    assert alert["score"] == 0

    decision = {
        "status": "UNDER_REVIEW",
        "expected_status": "PENDING_REVIEW",
        "note": "Synthetic end-to-end investigation note.",
    }
    viewer_result = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client, "viewer"),
        json=decision,
    )
    reviewed = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client, "reviewer"),
        json=decision,
    )
    assert viewer_result.status_code == 403
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "UNDER_REVIEW"
    assert reviewed.json()["review_history"][0]["reviewer_name"] == "Test Reviewer"

    deletion = client.request(
        "DELETE",
        f"/api/v1/iris-enrollments/{query_enrollment['id']}/biometric-data",
        headers=auth_headers(client, "admin"),
        json={"confirmation": f"DELETE {query_enrollment['id']}"},
    )
    assert deletion.status_code == 200
    assert deletion.json()["preserved_review_count"] == 1
    archive = client.get(
        f"/api/v1/biometric-deletion-events/{deletion.json()['id']}",
        headers=auth_headers(client, "admin"),
    )
    assert archive.status_code == 200
    assert archive.json()["preserved_reviews"][0]["note"] == decision["note"]

    with session_factory() as db:
        assert db.get(Registration, candidate_registration_id) is not None
        assert db.get(Registration, query_registration_id) is not None
        assert db.get(IrisEnrollment, candidate_enrollment["id"]) is not None
        assert db.get(IrisEnrollment, query_enrollment["id"]) is None
        assert db.query(IrisMatchResult).count() == 0
        assert db.query(DuplicateAlert).count() == 0
        assert db.query(BiometricDeletionEvent).count() == 1
        assert db.query(BiometricDeletionReviewArchive).count() == 1


def test_registration_commit_failure_rolls_back_the_insert(api_client) -> None:
    client, session_factory = api_client
    previous_database_override = app.dependency_overrides[get_db]

    def failing_database():
        db = session_factory()
        db.info["fail_commit_after_flush"] = True
        try:
            yield db
        finally:
            db.close()

    def fail_commit_after_flush(session: Session) -> None:
        if session.info.pop("fail_commit_after_flush", False):
            session.flush()
            raise SQLAlchemyError("synthetic database failure")

    event.listen(Session, "before_commit", fail_commit_after_flush)
    app.dependency_overrides[get_db] = failing_database
    try:
        response = client.post(
            "/api/v1/registrations",
            json={
                "synthetic_voter_id": "IV-ROLL01",
                "full_name": "Synthetic Rollback Voter",
                "date_of_birth": "1990-04-12",
                "address": "Synthetic rollback test address",
            },
        )
    finally:
        event.remove(Session, "before_commit", fail_commit_after_flush)
        app.dependency_overrides[get_db] = previous_database_override

    assert response.status_code == 500
    with session_factory() as db:
        assert db.query(Registration).filter_by(synthetic_voter_id="IV-ROLL01").count() == 0


def test_matching_database_failure_reports_saved_enrollment_without_alerts(
    api_client,
    monkeypatch,
) -> None:
    client, session_factory = api_client

    def fail_matching(*_args, **_kwargs):
        raise SQLAlchemyError("synthetic matching database failure")

    monkeypatch.setattr(iris_enrollment_routes, "run_1n_matching", fail_matching)
    response = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        data={"eye_side": "left"},
        files={"file": ("synthetic-eye.png", synthetic_iris_png(), "image/png")},
    )

    assert response.status_code == 503
    assert response.json()["detail"]["message"] == (
        "Iris enrollment was saved, but matching could not be completed. "
        "No new duplicate alert was created; an authorized reviewer "
        "can inspect the status and retry if appropriate."
    )
    saved_id = response.json()["detail"]["enrollment"]["id"]
    with session_factory() as db:
        enrollment = db.get(IrisEnrollment, saved_id)
        assert enrollment is not None
        assert enrollment.status == "PROCESSED"
        assert enrollment.template_ciphertext is not None
        assert enrollment.matching_status == "ENROLLED"
        assert db.query(IrisMatchResult).count() == 0
        assert db.query(DuplicateAlert).count() == 0


def test_unhandled_database_errors_are_generic_and_do_not_leak_details(api_client) -> None:
    client, session_factory = api_client
    previous_database_override = app.dependency_overrides[get_db]
    database_detail = "private database connection detail"

    def failing_database():
        db = session_factory()

        def fail_query(*_args, **_kwargs):
            raise SQLAlchemyError(database_detail)

        db.query = fail_query
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = failing_database
    try:
        response = client.get("/api/v1/registrations")
    finally:
        app.dependency_overrides[get_db] = previous_database_override

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "A database operation could not be completed. Please retry."
    )
    assert database_detail not in response.text


def test_request_validation_response_never_echoes_a_password(api_client) -> None:
    client, _ = api_client
    secret = "synthetic-secret-password-" + "x" * 110
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "reviewer", "password": secret},
    )

    assert response.status_code == 422
    assert secret not in response.text
    assert "input" not in response.json()["detail"][0]
