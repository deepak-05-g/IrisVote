import pytest
from sqlalchemy import event
from sqlalchemy.exc import SQLAlchemyError

from app.models.biometric_audit import BiometricDeletionEvent
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, DuplicateAlertReview, IrisMatchResult
from app.models.registration import Registration
from tests.auth_helpers import auth_headers
from tests.iris_fixtures import synthetic_iris_png


def create_alert(client):
    reviewer = auth_headers(client)
    created = client.post("/api/v1/registrations", headers=reviewer, json={"synthetic_voter_id": "IV-STATE1"})
    assert created.status_code == 201
    for registration in (1, created.json()["id"]):
        upload = client.post(
            f"/api/v1/registrations/{registration}/iris-enrollments", headers=reviewer,
            data={"eye_side": "left"}, files={"file": ("fixture.png", synthetic_iris_png(), "image/png")},
        )
        assert upload.status_code == 201
    [alert] = client.get("/api/v1/duplicate-alerts", headers=reviewer).json()
    return alert


def review(client, alert):
    return client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review", headers=auth_headers(client),
        json={"status": "UNDER_REVIEW", "note": "Synthetic case review note.", "expected_revision": alert["revision"]},
    )


def remove(client, enrollment_id):
    return client.request(
        "DELETE", f"/api/v1/iris-enrollments/{enrollment_id}/biometric-data",
        headers=auth_headers(client, "admin"), json={"confirmation": f"DELETE {enrollment_id}"},
    )


def test_retry_preserves_reviewed_evidence_and_delete_scrubs_all_versions(api_client, monkeypatch):
    client, sessions = api_client
    reviewer = auth_headers(client)
    alert = create_alert(client)
    assert review(client, alert).status_code == 200
    assert review(client, alert).status_code == 409
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "0.21")
    query = alert["enrollment_id"]
    assert client.post(f"/api/v1/iris-enrollments/{query}/match", headers=reviewer).status_code == 200
    records = client.get("/api/v1/duplicate-alerts", headers=reviewer).json()
    assert len(records) == 2
    historical = next(row for row in records if row["id"] == alert["id"])
    active = next(row for row in records if row["superseded_at"] is None)
    assert historical["threshold"] == alert["threshold"]
    assert historical["status"] == "UNDER_REVIEW"
    assert historical["superseded_at"] is not None
    assert review(client, historical).status_code == 409
    assert active["threshold"] == 0.21 and active["status"] == "PENDING_REVIEW"
    deleted = remove(client, alert["candidate_enrollment_id"])
    assert deleted.status_code == 200
    assert deleted.json()["affected_alert_count"] == 2
    assert deleted.json()["preserved_review_count"] == 1
    status = client.get(f"/api/v1/iris-enrollments/{query}/matching-status", headers=reviewer).json()
    assert status["matching_status"] == "ENROLLED"
    assert status["potential_match_count"] == 0
    with sessions() as db:
        assert db.query(DuplicateAlert).count() == db.query(IrisMatchResult).count() == 0
        assert {row.status for row in db.query(Registration)} == {"PENDING_REVIEW"}


@pytest.mark.parametrize("operation", ["review", "retry", "delete"])
def test_workflow_rolls_back_failed_commits(api_client, monkeypatch, operation):
    client, sessions = api_client
    alert = create_alert(client)
    reviewer = auth_headers(client)
    auth_headers(client, "admin")
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "0.23")
    query = alert["enrollment_id"]

    def refuse_commit(session):
        raise SQLAlchemyError("Synthetic transaction failure")

    event.listen(sessions, "before_commit", refuse_commit)
    try:
        if operation == "review":
            response = review(client, alert)
        elif operation == "retry":
            response = client.post(f"/api/v1/iris-enrollments/{query}/match", headers=reviewer)
        else:
            response = remove(client, alert["candidate_enrollment_id"])
    finally:
        event.remove(sessions, "before_commit", refuse_commit)
    assert response.status_code == 500
    with sessions() as db:
        stored = db.get(DuplicateAlert, alert["id"])
        assert stored.revision == 1 and stored.superseded_at is None
        assert db.query(IrisEnrollment).count() == 2
        assert db.query(DuplicateAlert).count() == db.query(IrisMatchResult).count() == 1
        assert db.query(DuplicateAlertReview).count() == db.query(BiometricDeletionEvent).count() == 0
    assert client.post(f"/api/v1/iris-enrollments/{query}/match", headers=reviewer).status_code == 200


def test_deleted_enrollment_reference_is_not_reused_by_later_upload(api_client):
    client, _ = api_client
    original = create_alert(client)["enrollment_id"]
    assert remove(client, original).status_code == 200
    upload = client.post(
        "/api/v1/registrations/1/iris-enrollments", headers=auth_headers(client),
        data={"eye_side": "left"}, files={"file": ("fixture.png", synthetic_iris_png(), "image/png")},
    )
    assert upload.status_code == 201 and upload.json()["id"] != original
    assert remove(client, original).status_code == 404


def test_incomplete_scan_reports_progress_and_preserves_published_evidence(api_client):
    client, sessions = api_client
    alert = create_alert(client)
    reviewer = auth_headers(client)
    assert review(client, alert).status_code == 200
    registration = client.post(
        "/api/v1/registrations", headers=reviewer, json={"synthetic_voter_id": "IV-STATE2"},
    ).json()
    candidate = client.post(
        f"/api/v1/registrations/{registration['id']}/iris-enrollments", headers=reviewer,
        data={"eye_side": "left"}, files={"file": ("fixture.png", synthetic_iris_png(), "image/png")},
    )
    assert candidate.status_code == 201
    with sessions.begin() as db:
        db.get(IrisEnrollment, candidate.json()["id"]).template_ciphertext = b"synthetic invalid token"
    result = client.post(f"/api/v1/iris-enrollments/{alert['enrollment_id']}/match", headers=reviewer)
    assert result.status_code == 200
    assert result.json()["matching_status"] == "MATCHING_FAILED"
    assert result.json()["matching_failure_code"] == "INVALID_TEMPLATE"
    assert result.json()["comparison_count"] == 1
    assert result.json()["ranked_candidates"] == []
    detail = client.get(f"/api/v1/duplicate-alerts/{alert['id']}", headers=reviewer).json()
    assert detail["revision"] == 2 and detail["superseded_at"] is None
    assert len(detail["review_history"]) == 1
