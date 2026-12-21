import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.database.session import get_db
from app.main import app
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, IrisMatchResult
from app.models.officer import Officer
from app.models.registration import Registration
from tests.auth_helpers import TEST_OFFICER_PASSWORD
from tests.iris_fixtures import synthetic_iris_png


def race(*operations):
    start = Barrier(len(operations))

    def run(operation):
        start.wait(timeout=10)
        return operation()

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        return list(pool.map(run, operations))


@pytest.mark.parametrize("schema", ["fresh", "seeded"])
def test_migrated_postgres_privacy_workflow(schema, monkeypatch, test_officer_password_hash):
    dsn = os.getenv("IRISVOTE_POSTGRES_TEST_URL")
    if not dsn:
        pytest.skip("No disposable PostgreSQL test server configured.")
    url = make_url(dsn)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != "127.0.0.1"
        or url.database != "irisvote_security_test_fresh"
        or not url.port
        or url.query
    ):
        pytest.fail("Use the explicit loopback disposable PostgreSQL test databases.")
    url = url.set(database=f"irisvote_security_test_{schema}")
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    engine = create_engine(url, hide_parameters=True)
    try:
        if inspect(engine).get_table_names():
            pytest.fail("The disposable PostgreSQL test database must be empty.")
        config = Config("alembic.ini")
        cipher = Fernet(os.environ["IRIS_TEMPLATE_ENCRYPTION_KEY"].encode())
        legacy_token = cipher.encrypt(bytes(4096))
        if schema == "seeded":
            command.upgrade(config, "20261202_0003")
            with engine.begin() as connection:
                registration_id = connection.execute(text(
                    "INSERT INTO registrations (synthetic_voter_id, full_name, date_of_birth, address, status) "
                    "VALUES ('IV-LEGACY', 'Synthetic legacy record', DATE '1990-01-01', 'Fictional address', 'PENDING_REVIEW') "
                    "RETURNING id"
                )).scalar_one()
                legacy_id = connection.execute(text(
                    "INSERT INTO iris_enrollments (registration_id, eye_side, source, status, "
                    "template_ciphertext, mask_ciphertext, template_width, template_height, algorithm_version) "
                    "VALUES (:registration, 'right', 'manual', 'PROCESSED', :token, :token, 256, 64, "
                    "'opencv-hough-rubber-sheet-gabor-v1') RETURNING id"
                ), {"registration": registration_id, "token": legacy_token}).scalar_one()
                legacy_other_registration = connection.execute(text(
                    "INSERT INTO registrations (synthetic_voter_id, full_name, date_of_birth, address, status) "
                    "VALUES ('IV-OLD002', 'Second legacy fixture', DATE '1990-01-01', 'Fictional address', 'PENDING_REVIEW') RETURNING id"
                )).scalar_one()
                legacy_other_id = connection.execute(text(
                    "INSERT INTO iris_enrollments (registration_id, eye_side, source, status, matching_status, "
                    "template_ciphertext, mask_ciphertext, template_width, template_height, algorithm_version) "
                    "VALUES (:registration, 'right', 'manual', 'PROCESSED', 'MATCHING', :token, :token, 256, 64, "
                    "'opencv-hough-rubber-sheet-gabor-v1') RETURNING id"
                ), {"registration": legacy_other_registration, "token": legacy_token}).scalar_one()
                legacy_alert_id = connection.execute(text(
                    "INSERT INTO duplicate_alerts (enrollment_id, candidate_registration_id, candidate_enrollment_id, "
                    "score, threshold, valid_bits, angular_shift, eye_side, status, algorithm_version) "
                    "VALUES (:query, :registration, :candidate, 0.12, 0.3, 4096, 0, 'right', 'UNDER_REVIEW', "
                    "'opencv-hough-rubber-sheet-gabor-v1') RETURNING id"
                ), {"query": legacy_other_id, "registration": registration_id, "candidate": legacy_id}).scalar_one()
                connection.execute(text(
                    "INSERT INTO duplicate_alert_reviews (alert_id, previous_status, new_status, note, reviewer_id) "
                    "VALUES (:alert, 'PENDING_REVIEW', 'UNDER_REVIEW', 'Synthetic legacy review.', 'legacy-fixture')"
                ), {"alert": legacy_alert_id})
        # Both an empty database and a reachable older schema must fail readiness.
        from app.main import readiness_check
        with sessionmaker(engine)() as old:
            assert readiness_check(old).status_code == 503
        from io import StringIO
        script = StringIO()
        command.upgrade(Config("alembic.ini", output_buffer=script), "head", sql=True)
        assert "20261206_0007" in script.getvalue()
        command.upgrade(config, "head")
        command.check(config)
        sessions = sessionmaker(engine)

        def db_for_request():
            with sessions() as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, db_for_request)
        with sessions.begin() as db:
            if schema == "seeded":
                assert db.get(IrisEnrollment, legacy_id).template_ciphertext == legacy_token
                assert db.get(Registration, registration_id).full_name == "Synthetic legacy record"
                assert db.get(IrisEnrollment, legacy_id).template_format_version == 1
                assert db.get(IrisEnrollment, legacy_other_id).matching_status == "ENROLLED"
                assert db.get(DuplicateAlert, legacy_alert_id).revision == 1
                assert db.get(DuplicateAlert, legacy_alert_id).score == 0.12
                assert db.get(DuplicateAlert, legacy_alert_id).template_format_version == 1
            for role in ("ADMIN", "REVIEWER", "VIEWER"):
                db.add(Officer(
                    full_name=f"Synthetic {role}", username=role.lower(), role=role,
                    password_hash=test_officer_password_hash, is_active=True,
                ))

        with TestClient(app) as client:
            headers = {}
            for role in ("admin", "reviewer", "viewer"):
                login = client.post("/api/v1/auth/login", json={"username": role, "password": TEST_OFFICER_PASSWORD})
                assert login.status_code == 200
                headers[role] = {"Authorization": f"Bearer {login.json()['access_token']}"}
            assert client.get("/health/ready").status_code == 200
            overview = client.get("/api/v1/workspace/overview", headers=headers["reviewer"])
            assert overview.status_code == 200 and len(overview.json()["trend"]) == 14
            assert client.get("/api/v1/registrations").status_code == 401
            assert client.get("/api/v1/registrations", headers=headers["viewer"]).status_code == 403
            def register_same_id():
                return client.post("/api/v1/registrations", headers=headers["reviewer"],
                                   json={"synthetic_voter_id": "IV-PGRACE"})

            assert sorted(result.status_code for result in race(register_same_id, register_same_id)) == [201, 409]
            registrations, enrollments = [], []
            for synthetic_id in ("IV-PG0001", "IV-PG0002"):
                response = client.post(
                    "/api/v1/registrations", headers=headers["reviewer"],
                    json={"synthetic_voter_id": synthetic_id},
                )
                assert response.status_code == 201
                registrations.append(response.json()["id"])
                enrollment = client.post(
                    f"/api/v1/registrations/{registrations[-1]}/iris-enrollments",
                    headers=headers["reviewer"], data={"eye_side": "left"},
                    files={"file": ("synthetic.png", synthetic_iris_png(), "image/png")},
                )
                assert enrollment.status_code == 201
                enrollments.append(enrollment.json()["id"])
            if schema == "seeded":
                historical = client.get(f"/api/v1/duplicate-alerts/{legacy_alert_id}", headers=headers["viewer"]).json()
                assert historical["review_history"][0]["note"] == "Synthetic legacy review."
            [alert] = [
                item for item in client.get("/api/v1/duplicate-alerts", headers=headers["viewer"]).json()
                if item["enrollment_id"] == enrollments[1]
            ]
            assert alert["score"] == 0
            decision = {"status": "UNDER_REVIEW", "expected_status": "PENDING_REVIEW", "expected_revision": alert["revision"], "note": "Synthetic PostgreSQL review."}
            review_path = f"/api/v1/duplicate-alerts/{alert['id']}/review"
            assert client.patch(review_path, json=decision, headers=headers["viewer"]).status_code == 403
            assert client.patch(review_path, json=decision, headers=headers["reviewer"]).status_code == 200
            current = client.get(review_path.removesuffix("/review"), headers=headers["reviewer"]).json()
            same_status = {**decision, "expected_status": "UNDER_REVIEW", "expected_revision": current["revision"]}
            competing = race(
                lambda: client.patch(review_path, json={**same_status, "note": "First concurrent note."}, headers=headers["reviewer"]),
                lambda: client.patch(review_path, json={**same_status, "note": "Second concurrent note."}, headers=headers["admin"]),
            )
            assert sorted(result.status_code for result in competing) == [200, 409]
            current = client.get(review_path.removesuffix("/review"), headers=headers["reviewer"]).json()
            assert len(current["review_history"]) == 2
            match_path = f"/api/v1/iris-enrollments/{enrollments[1]}/match"
            def retry_match():
                return client.post(match_path, headers=headers["reviewer"])

            assert all(result.status_code == 200 for result in race(retry_match, retry_match))
            assert len(client.get("/api/v1/duplicate-alerts", headers=headers["viewer"]).json()) == (2 if schema == "seeded" else 1)
            delete_path = f"/api/v1/iris-enrollments/{enrollments[1]}/biometric-data"
            confirmation = {"confirmation": f"DELETE {enrollments[1]}"}
            def delete_template():
                return client.request("DELETE", delete_path, headers=headers["admin"], json=confirmation)

            deleted, reviewed, retried = race(
                delete_template,
                lambda: client.patch(
                    review_path, headers=headers["reviewer"],
                    json={**same_status, "expected_revision": current["revision"], "note": "Note racing with deletion."},
                ),
                retry_match,
            )
            assert deleted.status_code == 200
            assert reviewed.status_code in (200, 404)
            assert retried.status_code in (200, 404)
            assert delete_template().status_code == 404
            assert retry_match().status_code == 404
            audit_path = f"/api/v1/biometric-deletion-events/{deleted.json()['id']}"
            assert client.get(audit_path, headers=headers["reviewer"]).status_code == 403
            archive = client.get(audit_path, headers=headers["admin"]).json()
            assert archive["preserved_reviews"][0]["note"] == decision["note"]
            assert len(archive["preserved_reviews"]) == (3 if reviewed.status_code == 200 else 2)
            assert "score" not in archive["affected_alerts"][0]
            viewer = client.get("/api/v1/auth/me", headers=headers["viewer"]).json()
            account_path = f"/api/v1/officers/{viewer['id']}"
            administrative = race(
                lambda: client.patch(account_path, headers=headers["admin"],
                                     json={"role": "REVIEWER", "expected_revision": viewer["revision"]}),
                lambda: client.patch(account_path, headers=headers["admin"],
                                     json={"is_active": False, "expected_revision": viewer["revision"]}),
            )
            assert sorted(result.status_code for result in administrative) == [200, 409]
            assert client.get("/api/v1/auth/me", headers=headers["viewer"]).status_code == 401
        with sessions() as db:
            assert all(db.get(Registration, id).status == "PENDING_REVIEW" for id in registrations)
            assert db.get(IrisEnrollment, enrollments[1]) is None
            assert db.query(IrisMatchResult).count() == 0
            assert db.query(DuplicateAlert).count() == (1 if schema == "seeded" else 0)
            assert len(cipher.decrypt(db.get(IrisEnrollment, enrollments[0]).template_ciphertext)) == 4096
    finally:
        engine.dispose()
