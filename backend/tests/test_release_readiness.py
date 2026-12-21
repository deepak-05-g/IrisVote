import asyncio
import secrets

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.config import (
    get_cors_origins,
    get_runtime_environment,
    validate_runtime_configuration,
)
from app.main import app
from app.middleware import MAX_REQUEST_BODY_BYTES, RequestBodyLimitMiddleware
from tests.auth_helpers import auth_headers
from app.routes.iris_enrollments import MAX_UPLOAD_BYTES


def test_missing_environment_mode_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("IRISVOTE_ENV")

    with pytest.raises(RuntimeError, match="IRISVOTE_ENV is not configured"):
        get_runtime_environment()


def test_startup_rejects_missing_template_key_without_echoing_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("IRIS_TEMPLATE_ENCRYPTION_KEY")

    with pytest.raises(RuntimeError, match="IRIS_TEMPLATE_ENCRYPTION_KEY") as error:
        with TestClient(app):
            pass

    assert "Fernet" not in str(error.value)


def test_startup_rejects_invalid_jwt_secret_without_echoing_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = "synthetic-invalid-jwt-secret"
    monkeypatch.setenv("OFFICER_JWT_SECRET", marker)

    with pytest.raises(RuntimeError, match="OFFICER_JWT_SECRET") as error:
        validate_runtime_configuration()

    assert marker not in str(error.value)


def test_production_rejects_development_jwt_placeholder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("IRISVOTE_ENV", "production")
    monkeypatch.setenv(
        "OFFICER_JWT_SECRET",
        "replace_with_a_generated_random_secret",
    )

    with pytest.raises(RuntimeError, match="OFFICER_JWT_SECRET"):
        validate_runtime_configuration()


def test_production_requires_explicit_cors_origins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("IRISVOTE_ENV", "production")
    monkeypatch.setenv(
        "OFFICER_JWT_SECRET",
        "test-only-officer-jwt-secret-not-for-production-123456",
    )
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "")

    with pytest.raises(RuntimeError, match="CORS_ALLOWED_ORIGINS"):
        validate_runtime_configuration()


def test_production_rejects_development_database_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = "change_this_for_local_development"
    monkeypatch.setenv("IRISVOTE_ENV", "production")
    monkeypatch.setenv(
        "OFFICER_JWT_SECRET",
        "test-only-officer-jwt-secret-not-for-production-123456",
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        f"postgresql+psycopg://irisvote:{marker}@localhost:5433/irisvote",
    )
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://demo.example.test")
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)

    with pytest.raises(RuntimeError, match="DATABASE_URL") as error:
        validate_runtime_configuration()

    assert marker not in str(error.value)


def test_valid_production_configuration_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_password = "synthetic-database-password-for-validation-only"
    monkeypatch.setenv("IRISVOTE_ENV", "production")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://irisvote:"
        f"{database_password}@localhost:5433/irisvote",
    )
    monkeypatch.setenv("POSTGRES_PASSWORD", database_password)
    monkeypatch.setenv("OFFICER_JWT_SECRET", secrets.token_urlsafe(48))
    monkeypatch.setenv("IRIS_TEMPLATE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://demo.example.test")

    validate_runtime_configuration()


def test_cors_rejects_wildcards_and_accepts_explicit_origins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("IRISVOTE_ENV", "production")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*")
    with pytest.raises(RuntimeError, match="CORS_ALLOWED_ORIGINS"):
        get_cors_origins()

    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "https://demo.example.test, https://officers.example.test/",
    )
    assert get_cors_origins() == [
        "https://demo.example.test",
        "https://officers.example.test",
    ]


def test_health_and_readiness_responses_include_security_headers(api_client) -> None:
    client, _ = api_client

    assert app.debug is False
    legacy_health = client.get("/health")
    live = client.get("/health/live")
    ready = client.get("/health/ready")

    assert legacy_health.status_code == 200
    assert live.status_code == 200
    assert live.json()["status"] == "ok"
    assert ready.status_code == 200
    assert ready.json() == {
        "status": "ready",
        "dependencies": {"database": "ok"},
    }
    for response in (live, ready):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["permissions-policy"] == (
            "camera=(), microphone=(), geolocation=()"
        )


def test_readiness_failure_is_generic_and_returns_service_unavailable(
    api_client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = api_client
    marker = "synthetic-private-database-detail"

    def fail_probe(_db) -> None:
        raise SQLAlchemyError(marker)

    monkeypatch.setattr("app.main._probe_database", fail_probe)
    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "dependency": "database",
    }
    assert marker not in response.text


def test_rejects_oversized_request_body_before_parsing(api_client) -> None:
    client, _ = api_client
    response = client.post(
        "/api/v1/registrations",
        content=b"x" * (MAX_REQUEST_BODY_BYTES + 1),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json() == {
        "detail": "Request body exceeds the allowed size."
    }


def test_rejects_upload_larger_than_image_limit(api_client) -> None:
    client, _ = api_client
    response = client.post(
        "/api/v1/registrations/1/iris-enrollments",
        headers=auth_headers(client),
        data={"eye_side": "left"},
        files={
            "file": (
                "oversized.png",
                b"x" * (MAX_UPLOAD_BYTES + 1),
                "image/png",
            )
        },
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "Image must be 10 MB or smaller."


def test_streamed_request_body_is_limited_without_content_length() -> None:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/upload",
        "raw_path": b"/upload",
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("test", 1234),
        "server": ("test", 80),
    }
    request_messages = [
        {"type": "http.request", "body": b"oversized", "more_body": False}
    ]
    response_messages = []

    async def receive():
        return request_messages.pop(0)

    async def send(message) -> None:
        response_messages.append(message)

    async def endpoint(_scope, receive, _send) -> None:
        await receive()

    middleware = RequestBodyLimitMiddleware(endpoint, max_body_bytes=4)
    asyncio.run(middleware(scope, receive, send))

    response_start = next(
        message
        for message in response_messages
        if message["type"] == "http.response.start"
    )
    response_body = next(
        message["body"]
        for message in response_messages
        if message["type"] == "http.response.body"
    )
    assert response_start["status"] == 413
    assert b"oversized" not in response_body


def test_unexpected_api_errors_do_not_echo_or_log_internal_details(
    api_client,
    caplog: pytest.LogCaptureFixture,
) -> None:
    marker = "synthetic-private-error-detail"

    def fail_request() -> None:
        raise RuntimeError(marker)

    test_path = "/_release-readiness/unexpected-error"
    app.add_api_route(test_path, fail_request, methods=["GET"], include_in_schema=False)
    try:
        with TestClient(app) as client:
            response = client.get(test_path)
    finally:
        app.router.routes[:] = [
            route
            for route in app.router.routes
            if getattr(route, "path", None) != test_path
        ]

    assert response.status_code == 500
    assert response.json() == {
        "detail": "An unexpected server error occurred. Please retry."
    }
    assert marker not in response.text
    assert marker not in caplog.text


def test_invalid_fernet_example_placeholder_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    placeholder = "replace_with_a_generated_fernet_key"
    monkeypatch.setenv(
        "IRIS_TEMPLATE_ENCRYPTION_KEY",
        placeholder,
    )

    with pytest.raises(RuntimeError, match="IRIS_TEMPLATE_ENCRYPTION_KEY") as error:
        validate_runtime_configuration()

    assert placeholder not in str(error.value)
