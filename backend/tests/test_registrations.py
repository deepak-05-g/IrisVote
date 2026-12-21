from datetime import date
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.models.registration import Registration
from app.routes.registrations import create_registration
from app.schemas.registration import RegistrationCreate
from tests.auth_helpers import auth_headers

VALID_PAYLOAD = {"synthetic_voter_id": "IV-ABC123"}
REGISTRATION_PATH = "/api/v1/registrations"


def test_missing_required_fields(api_client) -> None:
    client, _ = api_client
    response = client.post(REGISTRATION_PATH, json={}, headers=auth_headers(client))
    assert response.status_code == 422


def test_invalid_synthetic_voter_id(api_client) -> None:
    client, _ = api_client
    response = client.post(REGISTRATION_PATH, json={"synthetic_voter_id": "EPIC-123"}, headers=auth_headers(client))
    assert response.status_code == 422


def test_rejects_caller_supplied_personal_fields(api_client) -> None:
    client, _ = api_client
    payload = {**VALID_PAYLOAD, "date_of_birth": "1990-04-12", "full_name": "Synthetic fixture"}
    response = client.post(REGISTRATION_PATH, json=payload, headers=auth_headers(client))
    assert response.status_code == 422


def test_successful_registration(api_client) -> None:
    client, session_factory = api_client
    response = client.post(REGISTRATION_PATH, json=VALID_PAYLOAD, headers=auth_headers(client))
    assert response.status_code == 201
    assert response.json()["status"] == "PENDING_REVIEW"
    assert response.json()["synthetic_voter_id"] == "IV-ABC123"
    assert set(response.json()) == {"id", "synthetic_voter_id", "status", "created_at"}
    with session_factory() as db:
        registration = db.get(Registration, response.json()["id"])
        assert registration.full_name == "Synthetic IV-ABC123"
        assert registration.date_of_birth == date(1990, 1, 1)
        assert registration.address == "Fictional demonstration address"
        assert registration.contact_number is None


def test_duplicate_voter_id(api_client) -> None:
    client, _ = api_client
    assert client.post(REGISTRATION_PATH, json=VALID_PAYLOAD, headers=auth_headers(client)).status_code == 201
    response = client.post(REGISTRATION_PATH, json=VALID_PAYLOAD, headers=auth_headers(client))
    assert response.status_code == 409


def test_database_error_handling() -> None:
    db = MagicMock()
    db.query.return_value.filter_by.return_value.first.return_value = None
    db.commit.side_effect = SQLAlchemyError("database unavailable")
    with pytest.raises(Exception) as error:
        create_registration(RegistrationCreate(**VALID_PAYLOAD), MagicMock(), db)
    assert getattr(error.value, "status_code", None) == 500


def test_integrity_errors_are_only_reported_as_duplicate_ids_when_identified() -> None:
    duplicate_db = MagicMock()
    duplicate_db.query.return_value.filter_by.return_value.first.return_value = None
    duplicate_db.commit.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("UNIQUE constraint failed: registrations.synthetic_voter_id"),
    )
    with pytest.raises(HTTPException) as duplicate_error:
        create_registration(RegistrationCreate(**VALID_PAYLOAD), MagicMock(), duplicate_db)
    assert getattr(duplicate_error.value, "status_code", None) == 409
    duplicate_db.rollback.assert_called_once()

    unrelated_db = MagicMock()
    unrelated_db.query.return_value.filter_by.return_value.first.return_value = None
    unrelated_db.commit.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("some unrelated constraint failed"),
    )
    with pytest.raises(HTTPException) as unrelated_error:
        create_registration(RegistrationCreate(**VALID_PAYLOAD), MagicMock(), unrelated_db)
    assert getattr(unrelated_error.value, "status_code", None) == 500
    unrelated_db.rollback.assert_called_once()
