import pytest

from app.models.iris_match import DuplicateAlertReview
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


def _enroll(client, registration_id: int) -> None:
    response = client.post(
        f"/api/v1/registrations/{registration_id}/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={"file": ("synthetic-eye.png", synthetic_iris_png(), "image/png")},
    )
    assert response.status_code == 201


def _create_actual_alerts(client, additional_registrations: int = 1) -> list[dict]:
    _enroll(client, 1)
    for index in range(additional_registrations):
        registration_id = _create_registration(client, f"OFF{index:03d}")
        _enroll(client, registration_id)
    response = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client))
    assert response.status_code == 200
    return response.json()


def _review(client, alert: dict, status: str, note: str) -> dict:
    response = client.patch(
        f"/api/v1/duplicate-alerts/{alert['id']}/review",
        headers=auth_headers(client),
        json={
            "status": status,
            "expected_status": alert["status"],
            "expected_revision": alert["revision"],
            "note": note,
        },
    )
    assert response.status_code == 200
    return response.json()


def _response_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return {
            key
            for item, nested in value.items()
            for key in ({item} | _response_keys(nested))
        }
    if isinstance(value, list):
        return {key for nested in value for key in _response_keys(nested)}
    return set()


def test_dashboard_summary_uses_persisted_registration_enrollment_and_alert_counts(api_client) -> None:
    client, _ = api_client
    alerts = _create_actual_alerts(client, additional_registrations=2)
    assert len(alerts) == 3

    pending = client.get(
        "/api/v1/officer-dashboard/summary",
        headers=auth_headers(client),
    )
    assert pending.status_code == 200
    assert pending.json() == {
        "total_registrations": 3,
        "total_iris_enrollments": 3,
        "total_duplicate_alerts": 3,
        "pending_review_alerts": 3,
        "under_review_alerts": 0,
        "dismissed_alerts": 0,
        "escalated_alerts": 0,
        "confirmed_potential_duplicate_alerts": 0,
    }

    _review(client, alerts[0], "UNDER_REVIEW", "Officer began reviewing both records.")
    _review(client, alerts[1], "DISMISSED", "Independent record review found no basis.")
    _review(client, alerts[2], "ESCALATED", "Requesting supervisor review of this case.")

    updated = client.get("/api/v1/officer-dashboard/summary", headers=auth_headers(client))
    assert updated.json()["pending_review_alerts"] == 0
    assert updated.json()["under_review_alerts"] == 1
    assert updated.json()["dismissed_alerts"] == 1
    assert updated.json()["escalated_alerts"] == 1
    assert updated.json()["total_duplicate_alerts"] == 3


def test_empty_dashboard_returns_zero_counts_and_empty_alert_list(api_client) -> None:
    client, session_factory = api_client
    with session_factory() as db:
        db.query(Registration).delete()
        db.commit()

    summary = client.get("/api/v1/officer-dashboard/summary", headers=auth_headers(client))
    alerts = client.get("/api/v1/duplicate-alerts", headers=auth_headers(client))
    assert summary.status_code == 200
    assert all(value == 0 for value in summary.json().values())
    assert alerts.status_code == 200
    assert alerts.json() == []


def test_dashboard_and_alert_endpoints_require_reviewer_access(api_client) -> None:
    client, _ = api_client

    summary = client.get("/api/v1/officer-dashboard/summary")
    alerts = client.get("/api/v1/duplicate-alerts")
    detail = client.get("/api/v1/duplicate-alerts/1")

    assert summary.status_code == 401
    assert alerts.status_code == 401
    assert detail.status_code == 401


def test_alert_list_filters_and_sorts_actual_persisted_distances(api_client) -> None:
    client, _ = api_client
    alerts = _create_actual_alerts(client, additional_registrations=2)
    assert len(alerts) == 3

    pending = client.get(
        "/api/v1/duplicate-alerts?status=PENDING_REVIEW",
        headers=auth_headers(client),
    )
    closest = client.get(
        "/api/v1/duplicate-alerts?sort_by=lowest_distance",
        headers=auth_headers(client),
    )

    assert pending.status_code == 200
    assert len(pending.json()) == 3
    distances = [alert["score"] for alert in closest.json()]
    assert distances == sorted(distances)
    assert all(alert["status"] == "PENDING_REVIEW" for alert in pending.json())


def test_alert_list_paginates_persisted_results_without_duplicates(api_client) -> None:
    client, _ = api_client
    expected_alerts = _create_actual_alerts(client, additional_registrations=2)

    first_page = client.get(
        "/api/v1/duplicate-alerts?limit=2&offset=0",
        headers=auth_headers(client),
    )
    second_page = client.get(
        "/api/v1/duplicate-alerts?limit=2&offset=2",
        headers=auth_headers(client),
    )

    first_ids = {alert["id"] for alert in first_page.json()}
    second_ids = {alert["id"] for alert in second_page.json()}
    assert len(first_ids) == 2
    assert len(second_ids) == 1
    assert first_ids.isdisjoint(second_ids)
    assert first_ids | second_ids == {alert["id"] for alert in expected_alerts}


def test_alert_detail_returns_safe_record_and_enrollment_comparison(api_client) -> None:
    client, _ = api_client
    alerts = _create_actual_alerts(client)
    alert = alerts[0]

    response = client.get(
        f"/api/v1/duplicate-alerts/{alert['id']}",
        headers=auth_headers(client),
    )

    assert response.status_code == 200
    detail = response.json()
    assert detail["query_registration"]["id"] == alert["query_registration"]["id"]
    assert detail["candidate_registration"]["id"] == alert["candidate_registration"]["id"]
    assert detail["query_registration"]["synthetic_voter_id"].startswith("IV-")
    assert detail["candidate_registration"]["full_name"].startswith("Synthetic ")
    assert detail["query_enrollment"]["eye_side"] == "left"
    assert detail["query_enrollment"]["processing_status"] == "PROCESSED"
    assert detail["query_enrollment"]["matching_status"] == "MATCHED_REVIEW_REQUIRED"
    assert detail["query_enrollment"]["created_at"]
    assert detail["candidate_enrollment"]["created_at"]
    assert detail["score"] == alert["score"]
    assert detail["threshold"] == alert["threshold"]
    assert detail["algorithm_version"]
    assert detail["template_format_version"] == 1
    assert "date_of_birth" not in detail["query_registration"]
    assert "address" not in detail["query_registration"]
    assert "contact_number" not in detail["query_registration"]
    response_keys = _response_keys(detail)
    assert not any(
        key.lower() != "template_format_version"
        and (
            "template" in key.lower()
            or "ciphertext" in key.lower()
            or "biometric_file" in key.lower()
        )
        for key in response_keys
    )


def test_invalid_alert_reference_and_filter_are_rejected(api_client) -> None:
    client, _ = api_client

    missing = client.get("/api/v1/duplicate-alerts/999", headers=auth_headers(client))
    invalid_filter = client.get(
        "/api/v1/duplicate-alerts?status=REJECTED",
        headers=auth_headers(client),
    )
    assert missing.status_code == 404
    assert invalid_filter.status_code == 422


def test_review_requires_meaningful_note_valid_transition_and_current_status(api_client) -> None:
    client, _ = api_client
    alert = _create_actual_alerts(client)[0]
    path = f"/api/v1/duplicate-alerts/{alert['id']}/review"

    short_note = client.patch(
        path,
        headers=auth_headers(client),
        json={
            "status": "UNDER_REVIEW",
            "expected_status": "PENDING_REVIEW",
            "expected_revision": alert["revision"],
            "note": "Started",
        },
    )
    invalid_transition = client.patch(
        path,
        headers=auth_headers(client),
        json={
            "status": "CONFIRMED_POTENTIAL_DUPLICATE",
            "expected_status": "PENDING_REVIEW",
            "expected_revision": alert["revision"],
            "note": "Confirming this for follow-up investigation.",
        },
    )
    stale_status = client.patch(
        path,
        headers=auth_headers(client),
        json={
            "status": "UNDER_REVIEW",
            "expected_status": "DISMISSED",
            "expected_revision": alert["revision"],
            "note": "Starting review with a stale status value.",
        },
    )
    legacy_update = client.patch(
        path,
        headers=auth_headers(client),
        json={
            "status": "UNDER_REVIEW",
            "note": "Starting review using the compatible Stage 4 request shape.",
        },
    )
    assert short_note.status_code == 422
    assert invalid_transition.status_code == 409
    assert stale_status.status_code == 409
    assert legacy_update.status_code == 422


def test_dismissal_preserves_auditable_review_history(api_client) -> None:
    client, session_factory = api_client
    alert = _create_actual_alerts(client)[0]

    dismissed = _review(
        client,
        alert,
        "DISMISSED",
        "Independent record review found no basis to retain this alert.",
    )
    assert dismissed["status"] == "DISMISSED"
    assert dismissed["reviewed_by"] == "00000000-0000-4000-8000-000000000002"
    assert len(dismissed["review_history"]) == 1
    event = dismissed["review_history"][0]
    assert event["previous_status"] == "PENDING_REVIEW"
    assert event["new_status"] == "DISMISSED"
    assert event["decision"] == "DISMISSED"
    assert event["reviewer_id"] == "00000000-0000-4000-8000-000000000002"
    assert event["reviewer_name"] == "Test Reviewer"
    assert event["note"]
    assert event["created_at"]

    listed = client.get(
        "/api/v1/duplicate-alerts?status=DISMISSED",
        headers=auth_headers(client),
    )
    detail = client.get(
        f"/api/v1/duplicate-alerts/{alert['id']}",
        headers=auth_headers(client),
    )
    assert len(listed.json()) == 1
    assert detail.json()["review_history"][0]["new_status"] == "DISMISSED"
    with session_factory() as db:
        review_event = db.query(DuplicateAlertReview).filter_by(alert_id=alert["id"]).one()
        assert review_event.reviewer_officer_id == "00000000-0000-4000-8000-000000000002"


def test_confirmation_follows_under_review_and_updates_live_summary(api_client) -> None:
    client, _ = api_client
    alert = _create_actual_alerts(client)[0]
    under_review = _review(
        client,
        alert,
        "UNDER_REVIEW",
        "Officer began reviewing both application records.",
    )
    confirmed = _review(
        client,
        under_review,
        "CONFIRMED_POTENTIAL_DUPLICATE",
        "Confirming only as a potential duplicate for further investigation.",
    )
    summary = client.get("/api/v1/officer-dashboard/summary", headers=auth_headers(client))

    assert confirmed["status"] == "CONFIRMED_POTENTIAL_DUPLICATE"
    assert len(confirmed["review_history"]) == 2
    assert summary.json()["confirmed_potential_duplicate_alerts"] == 1
    assert summary.json()["total_duplicate_alerts"] == 1
