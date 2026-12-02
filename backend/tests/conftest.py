import os
from datetime import date

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")

from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models.registration import Registration


@pytest.fixture
def api_client(monkeypatch: pytest.MonkeyPatch):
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
    monkeypatch.setenv("IRIS_REVIEWER_API_TOKEN", "test-reviewer-token")
    monkeypatch.setenv("IRIS_REVIEWER_ID", "test-reviewer")
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "0.30")
    with TestClient(app) as client:
        with session_factory() as db:
            db.add(
                Registration(
                    synthetic_voter_id="IV-TEST01",
                    full_name="Synthetic Voter",
                    date_of_birth=date(1990, 1, 1),
                    address="Synthetic testing address",
                    status="PENDING_REVIEW",
                )
            )
            db.commit()
        yield client, session_factory
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()
