from datetime import datetime, timedelta, timezone
import os

import jwt

from app import cli
from app.models.officer import Officer, OfficerAuditEvent
from app.security import JWT_ISSUER
from tests.auth_helpers import TEST_OFFICER_PASSWORD, auth_headers

ADMIN_ID = "00000000-0000-4000-8000-000000000001"
REVIEWER_ID = "00000000-0000-4000-8000-000000000002"
VIEWER_ID = "00000000-0000-4000-8000-000000000003"


def _login(client, username: str = "reviewer", password: str = TEST_OFFICER_PASSWORD):
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )


def test_login_is_case_insensitive_returns_identity_and_never_password_hash(api_client) -> None:
    client, _ = api_client

    response = _login(client, "ReVieWer")
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_at"]
    assert body["officer"]["id"] == REVIEWER_ID
    assert body["officer"]["role"] == "REVIEWER"
    assert "password_hash" not in body

    current = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert current.status_code == 200
    assert current.json()["full_name"] == "Test Reviewer"
    assert "password_hash" not in current.json()


def test_unknown_user_wrong_password_and_inactive_account_share_generic_failure(
    api_client,
    monkeypatch,
) -> None:
    client, session_factory = api_client
    wrong_password = _login(client, "reviewer", "incorrect-password")
    unknown_user = _login(client, "unknown-user")
    with session_factory() as db:
        db.query(Officer).filter_by(id=VIEWER_ID).update({"is_active": False})
        db.commit()
    inactive = _login(client, "viewer")

    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert inactive.status_code == 401
    assert wrong_password.json()["detail"] == unknown_user.json()["detail"]
    assert unknown_user.json()["detail"] == inactive.json()["detail"]


def test_missing_invalid_expired_and_revoked_tokens_are_rejected(api_client) -> None:
    client, _ = api_client
    missing = client.get("/api/v1/auth/me")
    invalid = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-signed-token"},
    )
    officer_id = REVIEWER_ID
    now = datetime.now(timezone.utc)
    expired_token = jwt.encode(
        {
            "iss": JWT_ISSUER,
            "sub": officer_id,
            "iat": now - timedelta(minutes=2),
            "exp": now - timedelta(minutes=1),
            "jti": "expired-test-token",
            "ver": 0,
            "token_type": "access",
        },
        os.environ["OFFICER_JWT_SECRET"],
        algorithm="HS256",
    )
    expired = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert expired.status_code == 401

    headers = auth_headers(client)
    logout = client.post("/api/v1/auth/logout", headers=headers)
    after_logout = client.get("/api/v1/auth/me", headers=headers)
    assert logout.status_code == 204
    assert after_logout.status_code == 401


def test_login_rate_limit_is_configurable_and_returns_429(api_client, monkeypatch) -> None:
    client, _ = api_client
    monkeypatch.setenv("OFFICER_LOGIN_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("OFFICER_LOGIN_WINDOW_SECONDS", "60")

    first = _login(client, "reviewer", "wrong-password")
    second = _login(client, "reviewer", "wrong-password")
    limited = _login(client)

    assert first.status_code == 401
    assert second.status_code == 401
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"


def test_viewer_can_read_dashboard_but_cannot_review_match_or_manage_accounts(api_client) -> None:
    client, _ = api_client
    headers = auth_headers(client, "viewer")

    summary = client.get("/api/v1/officer-dashboard/summary", headers=headers)
    alerts = client.get("/api/v1/duplicate-alerts", headers=headers)
    review = client.patch(
        "/api/v1/duplicate-alerts/1/review",
        headers=headers,
        json={
            "status": "DISMISSED",
            "note": "This decision note is valid but must not be accepted.",
        },
    )
    matching = client.post(
        "/api/v1/iris-enrollments/1/match",
        headers=headers,
    )
    officers = client.get("/api/v1/officers", headers=headers)

    assert summary.status_code == 200
    assert alerts.status_code == 200
    assert review.status_code == 403
    assert matching.status_code == 403
    assert officers.status_code == 403


def test_reviewer_can_review_but_cannot_manage_accounts(api_client) -> None:
    client, _ = api_client
    headers = auth_headers(client)

    summary = client.get("/api/v1/officer-dashboard/summary", headers=headers)
    account_list = client.get("/api/v1/officers", headers=headers)
    create_account = client.post(
        "/api/v1/officers",
        headers=headers,
        json={
            "full_name": "Unauthorized Admin",
            "username": "unauthorized-admin",
            "password": "Another-Long-Test-Password",
            "role": "ADMIN",
        },
    )
    self_escalation = client.patch(
        f"/api/v1/officers/{REVIEWER_ID}",
        headers=headers,
        json={"role": "ADMIN", "expected_revision": 0},
    )

    assert summary.status_code == 200
    assert account_list.status_code == 403
    assert create_account.status_code == 403
    assert self_escalation.status_code == 403


def test_admin_creates_accounts_enforces_unique_username_and_audits_changes(api_client) -> None:
    client, session_factory = api_client
    headers = auth_headers(client, "admin")
    payload = {
        "full_name": "Case Study Officer",
        "username": "Case.Officer",
        "password": "A-Long-Enough-Test-Password",
        "role": "VIEWER",
    }

    created = client.post("/api/v1/officers", headers=headers, json=payload)
    duplicate = client.post(
        "/api/v1/officers",
        headers=headers,
        json={**payload, "username": "case.officer"},
    )
    assert created.status_code == 201
    assert created.json()["username"] == "case.officer"
    assert "password_hash" not in created.json()
    assert duplicate.status_code == 409

    officer_id = created.json()["id"]
    changed_role = client.patch(
        f"/api/v1/officers/{officer_id}",
        headers=headers,
        json={"role": "REVIEWER", "expected_revision": 0},
    )
    deactivated = client.patch(
        f"/api/v1/officers/{officer_id}",
        headers=headers,
        json={"is_active": False, "expected_revision": 1},
    )
    accounts = client.get("/api/v1/officers", headers=headers)
    audit = client.get("/api/v1/officers/audit-events", headers=headers)

    assert changed_role.status_code == 200
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert all("password_hash" not in account for account in accounts.json())
    target_events = [
        event for event in audit.json() if event["target_officer_id"] == officer_id
    ]
    assert {event["action"] for event in target_events} >= {
        "OFFICER_CREATED",
        "ROLE_CHANGED",
        "DEACTIVATED",
    }
    with session_factory() as db:
        stored = db.get(Officer, officer_id)
        assert stored is not None
        assert stored.password_hash.startswith("$argon2id$")
        assert db.query(OfficerAuditEvent).filter_by(target_officer_id=officer_id).count() == 3


def test_account_changes_revoke_old_tokens_and_inactive_login_is_denied(api_client) -> None:
    client, _ = api_client
    admin_headers = auth_headers(client, "admin")
    old_reviewer_headers = auth_headers(client, "reviewer")
    before = client.get("/api/v1/auth/me", headers=old_reviewer_headers)
    changed = client.patch(
        f"/api/v1/officers/{REVIEWER_ID}",
        headers=admin_headers,
        json={"role": "VIEWER", "expected_revision": 0},
    )
    after = client.get("/api/v1/auth/me", headers=old_reviewer_headers)
    new_login = _login(client, "reviewer")
    assert before.status_code == 200
    assert changed.status_code == 200
    assert after.status_code == 401
    assert new_login.status_code == 200
    assert new_login.json()["officer"]["role"] == "VIEWER"

    deactivated = client.patch(
        f"/api/v1/officers/{REVIEWER_ID}",
        headers=admin_headers,
        json={"is_active": False, "expected_revision": 1},
    )
    inactive_login = _login(client, "reviewer")
    assert deactivated.status_code == 200
    assert inactive_login.status_code == 401


def test_administrator_cannot_change_own_role_or_disable_last_active_account(api_client) -> None:
    client, _ = api_client
    response = client.patch(
        f"/api/v1/officers/{ADMIN_ID}",
        headers=auth_headers(client, "admin"),
        json={"is_active": False, "expected_revision": 0},
    )
    assert response.status_code == 409
    assert "own role or account status" in response.json()["detail"]


def test_officer_account_management_rejects_empty_and_unknown_changes(api_client) -> None:
    client, _ = api_client
    headers = auth_headers(client, "admin")

    empty = client.patch(f"/api/v1/officers/{REVIEWER_ID}", headers=headers, json={})
    missing = client.patch(
        "/api/v1/officers/not-an-officer",
        headers=headers,
        json={"is_active": False, "expected_revision": 0},
    )
    self_registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Public Admin",
            "username": "public-admin",
            "password": "A-Long-Enough-Test-Password",
            "role": "ADMIN",
        },
    )

    assert empty.status_code == 422
    assert missing.status_code == 404
    assert self_registration.status_code == 404


def test_initial_admin_cli_uses_hidden_prompt_and_audits_creation(
    api_client,
    monkeypatch,
    capsys,
) -> None:
    _, session_factory = api_client
    with session_factory() as db:
        db.query(OfficerAuditEvent).delete()
        db.query(Officer).delete()
        db.commit()

    prompts = iter(
        [
            "Initial Administrator",
            "initial.admin",
        ]
    )
    hidden_prompts = iter(
        [
            "A-Long-Enough-Initial-Password",
            "A-Long-Enough-Initial-Password",
        ]
    )
    monkeypatch.setattr(cli, "SessionLocal", session_factory)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(prompts))
    monkeypatch.setattr(cli, "getpass", lambda _prompt: next(hidden_prompts))
    cli.create_initial_admin()

    with session_factory() as db:
        officer = db.query(Officer).one()
        event = db.query(OfficerAuditEvent).one()
        assert officer.role == "ADMIN"
        assert officer.password_hash.startswith("$argon2id$")
        assert officer.password_hash != "A-Long-Enough-Initial-Password"
        assert event.action == "BOOTSTRAP_ADMIN_CREATED"
        assert event.actor_officer_id is None
        assert event.target_officer_id == officer.id
    assert "A-Long-Enough-Initial-Password" not in capsys.readouterr().out


def test_initial_admin_cli_refuses_existing_accounts_before_password_prompt(
    api_client,
    monkeypatch,
) -> None:
    _, session_factory = api_client
    monkeypatch.setattr(cli, "SessionLocal", session_factory)
    monkeypatch.setattr(
        "builtins.input",
        lambda _prompt: (_ for _ in ()).throw(AssertionError("Prompt should not run")),
    )

    try:
        cli.create_initial_admin()
    except SystemExit as error:
        assert "no officer accounts exist" in str(error)
    else:
        raise AssertionError("Bootstrap must refuse when officer accounts already exist")
