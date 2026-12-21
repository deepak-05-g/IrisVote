import pytest
from sqlalchemy.exc import IntegrityError

from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, IrisMatchResult
from app.iris_engine.processing import ALGORITHM_VERSION, TEMPLATE_FORMAT_VERSION
from app.models.registration import Registration
from tests.auth_helpers import auth_headers
from tests.iris_fixtures import synthetic_iris_png


def _create_registration(client, suffix: str) -> int:
    response = client.post(
        "/api/v1/registrations",
        headers=auth_headers(client),
        json={
            "synthetic_voter_id": f"IV-{suffix}",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _enroll(client, registration_id: int, eye_side: str, image: bytes | None = None):
    return client.post(
        f"/api/v1/registrations/{registration_id}/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": eye_side},
        files={"file": ("synthetic-eye.png", image or synthetic_iris_png(), "image/png")},
    )


def test_new_enrollment_searches_existing_same_eye_and_creates_review_alert(api_client) -> None:
    client, session_factory = api_client
    first = _enroll(client, 1, "left")
    assert first.status_code == 201
    assert "matching_status" not in first.json()
    assert "potential_match_count" not in first.json()
    second_registration = _create_registration(client, "TEST02")

    second = _enroll(client, second_registration, "left")
    assert second.status_code == 201
    assert second.json()["algorithm_version"] == ALGORITHM_VERSION
    assert second.json()["template_format_version"] == TEMPLATE_FORMAT_VERSION
    status_path = f"/api/v1/iris-enrollments/{second.json()['id']}/matching-status"
    assert client.get(status_path).status_code == 401
    matching_status = client.get(status_path, headers=auth_headers(client))
    assert matching_status.status_code == 200
    assert matching_status.json()["matching_status"] == "MATCHED_REVIEW_REQUIRED"
    assert matching_status.json()["potential_match_count"] == 1

    denied = client.get("/api/v1/duplicate-alerts")
    alerts = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client))
    assert denied.status_code == 401
    assert alerts.status_code == 200
    assert len(alerts.json()) == 1
    assert alerts.json()[0]["score"] == 0.0
    assert alerts.json()[0]["algorithm_version"] == ALGORITHM_VERSION
    assert alerts.json()[0]["template_format_version"] == TEMPLATE_FORMAT_VERSION
    assert alerts.json()[0]["threshold"] == 0.3
    assert alerts.json()[0]["status"] == "PENDING_REVIEW"
    assert alerts.json()[0]["query_registration"]["id"] == second_registration
    assert alerts.json()[0]["candidate_registration"]["id"] == 1

    with session_factory() as db:
        results = db.query(IrisMatchResult).all()
        assert len(results) == 1
        assert results[0].normalized_hamming_distance == 0
        assert results[0].template_format_version == TEMPLATE_FORMAT_VERSION


def test_matching_excludes_same_registration_and_opposite_eye(api_client) -> None:
    client, session_factory = api_client
    _enroll(client, 1, "left")
    repeated = _enroll(client, 1, "left")
    assert repeated.status_code == 201

    right_registration = _create_registration(client, "TEST02")
    right = _enroll(client, right_registration, "right")
    assert right.status_code == 201

    retry = client.post(
        f"/api/v1/iris-enrollments/{repeated.json()['id']}/match",
        headers=auth_headers(client),
    )
    assert retry.status_code == 200
    assert retry.json()["comparison_count"] == 0
    assert retry.json()["ranked_candidates"] == []
    with session_factory() as db:
        assert db.query(DuplicateAlert).count() == 0


def test_officer_endpoints_reject_missing_invalid_and_unconfigured_authentication(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api_client

    missing = client.get("/api/v1/duplicate-alerts")
    invalid = client.get(
        "/api/v1/duplicate-alerts",
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert missing.status_code == 401
    assert invalid.status_code == 401

    monkeypatch.delenv("OFFICER_JWT_SECRET", raising=False)
    unconfigured = client.get(
        "/api/v1/duplicate-alerts",
        headers=auth_headers(client),
    )
    assert unconfigured.status_code == 503


def test_ranked_results_include_best_candidate_template_per_registration(api_client) -> None:
    client, _ = api_client
    query = _enroll(client, 1, "left")
    first_candidate = _create_registration(client, "TEST02")
    _enroll(client, first_candidate, "left", synthetic_iris_png(variant=0.4))
    second_candidate = _create_registration(client, "TEST03")
    _enroll(client, second_candidate, "left", synthetic_iris_png(variant=1.2))
    target_registration = _create_registration(client, "TEST04")
    target = _enroll(client, target_registration, "left")

    ranked = client.get(
        f"/api/v1/iris-enrollments/{target.json()['id']}/matches",
        headers=auth_headers(client),
    )
    assert ranked.status_code == 200
    candidates = ranked.json()["results"]
    assert len(candidates) == 3
    assert [candidate["score"] for candidate in candidates] == sorted(
        candidate["score"] for candidate in candidates
    )
    assert all(candidate["eye_side"] == "left" for candidate in candidates)
    assert "matching_status" not in query.json()


def test_repeated_matching_reuses_comparison_and_alert_rows(api_client) -> None:
    client, session_factory = api_client
    _enroll(client, 1, "left")
    candidate_id = _create_registration(client, "TEST02")
    query = _enroll(client, candidate_id, "left")

    repeated = client.post(
        f"/api/v1/iris-enrollments/{query.json()['id']}/match",
        headers=auth_headers(client),
    )
    assert repeated.status_code == 200
    assert repeated.json()["comparison_count"] == 1
    assert repeated.json()["potential_match_count"] == 1
    with session_factory() as db:
        assert db.query(DuplicateAlert).count() == 1


def test_review_authentication_audit_and_no_registration_mutation(api_client) -> None:
    client, session_factory = api_client
    _enroll(client, 1, "left")
    candidate_registration = _create_registration(client, "TEST02")
    _enroll(client, candidate_registration, "left")
    alert = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client)).json()[0]

    denied = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        json={
            "status": "DISMISSED",
            "expected_status": "PENDING_REVIEW",
            "expected_revision": 1,
            "note": "Inspected registration records",
        },
    )
    review = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client),
        json={
            "status": "UNDER_REVIEW",
            "expected_status": "PENDING_REVIEW",
            "expected_revision": 1,
            "note": "Requesting independent record comparison.",
        },
    )
    assert denied.status_code == 401
    assert review.status_code == 200
    assert review.json()["status"] == "UNDER_REVIEW"
    assert review.json()["reviewed_by"] == "00000000-0000-4000-8000-000000000002"
    assert review.json()["review_history"][0]["reviewer_id"] == "00000000-0000-4000-8000-000000000002"

    add_note = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client),
        json={
            "status": "UNDER_REVIEW",
            "expected_status": "UNDER_REVIEW",
            "expected_revision": 2,
            "note": "Cross-check requested from a second officer.",
        },
    )
    assert add_note.status_code == 200
    assert add_note.json()["review_history"][-1]["previous_status"] == "UNDER_REVIEW"
    assert add_note.json()["review_history"][-1]["new_status"] == "UNDER_REVIEW"

    second_decision = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client),
        json={
            "status": "DISMISSED",
            "expected_status": "UNDER_REVIEW",
            "expected_revision": 3,
            "note": "Independent review found no basis to retain the alert.",
        },
    )
    assert second_decision.status_code == 200
    assert len(second_decision.json()["review_history"]) == 3
    with session_factory() as db:
        registrations = db.query(Registration).order_by(Registration.id).all()
        assert [registration.status for registration in registrations] == [
            "PENDING_REVIEW",
            "PENDING_REVIEW",
        ]


def test_invalid_review_note_and_status_are_rejected(api_client) -> None:
    client, _ = api_client
    _enroll(client, 1, "left")
    candidate_registration = _create_registration(client, "TEST02")
    _enroll(client, candidate_registration, "left")
    alert = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client)).json()[0]

    blank_note = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client),
        json={
            "status": "UNDER_REVIEW",
            "expected_status": "PENDING_REVIEW",
            "expected_revision": 1,
            "note": "   ",
        },
    )
    invalid_status = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client),
        json={
            "status": "REJECTED",
            "expected_status": "PENDING_REVIEW",
            "expected_revision": 1,
            "note": "Invalid status test.",
        },
    )
    assert blank_note.status_code == 422
    assert invalid_status.status_code == 422


def test_database_unique_constraint_blocks_duplicate_candidate_alert(api_client) -> None:
    client, session_factory = api_client
    _enroll(client, 1, "left")
    candidate_registration = _create_registration(client, "TEST02")
    _enroll(client, candidate_registration, "left")
    alert = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client)).json()[0]

    with session_factory() as db:
        duplicate = DuplicateAlert(
            enrollment_id=alert["enrollment_id"],
            candidate_registration_id=alert["candidate_registration_id"],
            candidate_enrollment_id=alert["candidate_enrollment_id"],
            score=alert["score"],
            threshold=alert["threshold"],
            valid_bits=alert["valid_bits"],
            angular_shift=alert["angular_shift"],
            eye_side=alert["eye_side"],
            status="PENDING_REVIEW",
            algorithm_version=alert["algorithm_version"],
        )
        db.add(duplicate)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_matching_failure_is_recorded_without_losing_new_enrollment(api_client) -> None:
    client, session_factory = api_client
    _enroll(client, 1, "left")
    corrupt_registration = _create_registration(client, "TEST02")
    corrupt = _enroll(client, corrupt_registration, "left")
    with session_factory() as db:
        candidate = db.get(IrisEnrollment, corrupt.json()["id"])
        candidate.template_ciphertext = b"invalid-ciphertext"
        db.commit()

    new_registration = _create_registration(client, "TEST03")
    response = _enroll(client, new_registration, "left")

    assert response.status_code == 503
    error_detail = response.json()["detail"]
    assert "enrollment was saved, but matching failed" in error_detail["message"]
    assert "No new duplicate alert was created" in error_detail["message"]
    saved_response = error_detail["enrollment"]
    assert saved_response["status"] == "PROCESSED"
    assert "matching_status" not in saved_response
    assert "matching_failure_code" not in saved_response
    with session_factory() as db:
        saved = db.get(IrisEnrollment, saved_response["id"])
        assert saved is not None
        assert saved.template_ciphertext is not None
        assert saved.matching_status == "MATCHING_FAILED"
        assert saved.matching_failure_code == "INVALID_TEMPLATE"
        assert (
            db.query(DuplicateAlert)
            .filter_by(enrollment_id=saved.id)
            .count()
            == 0
        )


def test_incompatible_candidate_dimensions_fail_matching_closed(api_client) -> None:
    client, session_factory = api_client
    _enroll(client, 1, "left")
    candidate_registration = _create_registration(client, "TEST02")
    _enroll(client, candidate_registration, "left")
    with session_factory() as db:
        candidate = db.query(IrisEnrollment).filter_by(registration_id=1).one()
        candidate.template_width -= 1
        db.commit()

    query_registration = _create_registration(client, "TEST03")
    response = _enroll(client, query_registration, "left")
    assert response.status_code == 503
    enrollment = response.json()["detail"]["enrollment"]
    with session_factory() as db:
        query = db.get(IrisEnrollment, enrollment["id"])
        assert query is not None
        assert query.matching_status == "MATCHING_FAILED"
        assert query.matching_failure_code == "INCOMPATIBLE_TEMPLATE"
        assert db.query(IrisMatchResult).filter_by(query_enrollment_id=query.id).count() == 0
        assert db.query(DuplicateAlert).filter_by(enrollment_id=query.id).count() == 0


def test_unsupported_template_format_fails_matching_without_publishing_evidence(api_client) -> None:
    client, session_factory = api_client
    candidate_registration = _create_registration(client, "FMT001")
    candidate_response = _enroll(client, candidate_registration, "left")
    with session_factory() as db:
        candidate = db.get(IrisEnrollment, candidate_response.json()["id"])
        candidate.template_format_version = TEMPLATE_FORMAT_VERSION + 1
        db.commit()

    query_registration = _create_registration(client, "FMT002")
    response = _enroll(client, query_registration, "left")

    assert response.status_code == 503
    saved = response.json()["detail"]["enrollment"]
    assert saved["template_format_version"] == TEMPLATE_FORMAT_VERSION
    with session_factory() as db:
        query = db.get(IrisEnrollment, saved["id"])
        assert query.matching_status == "MATCHING_FAILED"
        assert query.matching_failure_code == "INCOMPATIBLE_TEMPLATE"
        assert db.query(IrisMatchResult).filter_by(query_enrollment_id=query.id).count() == 0
        assert db.query(DuplicateAlert).filter_by(enrollment_id=query.id).count() == 0


def test_zero_threshold_matches_only_exact_processed_template(api_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = api_client
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "0")
    _enroll(client, 1, "left")
    new_registration = _create_registration(client, "TEST02")

    response = _enroll(client, new_registration, "left")
    matching_status = client.get(
        f"/api/v1/iris-enrollments/{response.json()['id']}/matching-status",
        headers=auth_headers(client),
    )

    assert response.status_code == 201
    assert matching_status.json()["matching_status"] == "MATCHED_REVIEW_REQUIRED"
    assert matching_status.json()["potential_match_count"] == 1
