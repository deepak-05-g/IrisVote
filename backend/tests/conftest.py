import os
from datetime import date

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["IRISVOTE_ENV"] = "test"
os.environ["IRIS_TEMPLATE_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["OFFICER_JWT_SECRET"] = (
    "test-only-officer-jwt-secret-not-for-production-123456"
)
os.environ["OFFICER_ACCESS_TOKEN_MINUTES"] = "15"
os.environ["OFFICER_LOGIN_MAX_ATTEMPTS"] = "5"
os.environ["OFFICER_LOGIN_WINDOW_SECONDS"] = "300"
os.environ["IRIS_MATCH_THRESHOLD"] = "0.30"
os.environ.pop("CORS_ALLOWED_ORIGINS", None)
os.environ.pop("IRISVOTE_RESEARCH_DATASET", None)

from app.auth import login_rate_limiter
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models.officer import Officer, OfficerAuditEvent
from app.models.registration import Registration
from argon2 import PasswordHasher
from tests.auth_helpers import (
    TEST_OFFICER_PASSWORD,
    AuthenticatedTestClient,
    auth_headers,
)

test_password_hasher = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1)


@pytest.fixture(scope="session")
def test_officer_password_hash() -> str:
    return test_password_hasher.hash(TEST_OFFICER_PASSWORD)


@pytest.fixture
def api_client(
    monkeypatch: pytest.MonkeyPatch,
    test_officer_password_hash: str,
):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setenv("IRIS_TEMPLATE_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv(
        "OFFICER_JWT_SECRET",
        "test-only-officer-jwt-secret-not-for-production-123456",
    )
    monkeypatch.setenv("OFFICER_ACCESS_TOKEN_MINUTES", "15")
    monkeypatch.setenv("OFFICER_LOGIN_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("OFFICER_LOGIN_WINDOW_SECONDS", "300")
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "0.30")
    login_rate_limiter.reset()
    with AuthenticatedTestClient(app) as client:
        with session_factory() as db:
            db.add_all(
                [
                    Registration(
                        synthetic_voter_id="IV-TEST01",
                        full_name="Synthetic Voter",
                        date_of_birth=date(1990, 1, 1),
                        address="Synthetic testing address",
                        status="PENDING_REVIEW",
                    ),
                    Officer(
                        id="00000000-0000-4000-8000-000000000001",
                        full_name="Test Administrator",
                        username="admin",
                        password_hash=test_officer_password_hash,
                        role="ADMIN",
                        is_active=True,
                    ),
                    Officer(
                        id="00000000-0000-4000-8000-000000000002",
                        full_name="Test Reviewer",
                        username="reviewer",
                        password_hash=test_officer_password_hash,
                        role="REVIEWER",
                        is_active=True,
                    ),
                    Officer(
                        id="00000000-0000-4000-8000-000000000003",
                        full_name="Test Viewer",
                        username="viewer",
                        password_hash=test_officer_password_hash,
                        role="VIEWER",
                        is_active=True,
                    ),
                ]
            )
            db.flush()
            db.add_all(
                [
                    OfficerAuditEvent(
                        target_officer_id="00000000-0000-4000-8000-000000000001",
                        action="BOOTSTRAP_ADMIN_CREATED",
                        new_role="ADMIN",
                        new_is_active=True,
                    ),
                    OfficerAuditEvent(
                        actor_officer_id="00000000-0000-4000-8000-000000000001",
                        target_officer_id="00000000-0000-4000-8000-000000000002",
                        action="OFFICER_CREATED",
                        new_role="REVIEWER",
                        new_is_active=True,
                    ),
                    OfficerAuditEvent(
                        actor_officer_id="00000000-0000-4000-8000-000000000001",
                        target_officer_id="00000000-0000-4000-8000-000000000003",
                        action="OFFICER_CREATED",
                        new_role="VIEWER",
                        new_is_active=True,
                    ),
                ]
            )
            db.commit()
        client.officer_headers = {}
        auth_headers(client)
        yield client, session_factory
    login_rate_limiter.reset()
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()
