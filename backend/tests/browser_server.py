"""Serve the built UI and fictional fixtures for the loopback browser suite."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


def main():
    url = make_url(os.environ["IRISVOTE_BROWSER_TEST_URL"])
    if (
        url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
        or not url.port or url.query or url.database != "irisvote_browser_test"
    ):
        raise SystemExit("The browser suite requires a dedicated loopback irisvote_browser_test database.")
    engine = create_engine(url, hide_parameters=True)
    try:
        if inspect(engine).get_table_names():
            raise SystemExit("The browser test database must be empty.")
    finally:
        engine.dispose()
    os.environ.update(
        DATABASE_URL=url.render_as_string(hide_password=False),
        IRISVOTE_ENV="test",
        IRIS_TEMPLATE_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        OFFICER_JWT_SECRET=os.urandom(32).hex(),
        IRISVOTE_RESEARCH_DATASET="approved-fixtures",
        IRIS_MATCH_THRESHOLD="0.30",
        OFFICER_ACCESS_TOKEN_MINUTES="15",
        OFFICER_LOGIN_MAX_ATTEMPTS="5",
        OFFICER_LOGIN_WINDOW_SECONDS="300",
        CORS_ALLOWED_ORIGINS="",
    )
    command.upgrade(Config("alembic.ini"), "head")

    import uvicorn
    from fastapi.responses import FileResponse
    from starlette.staticfiles import StaticFiles
    from app.database.session import SessionLocal
    from app.main import app
    from app.models.iris_enrollment import IrisEnrollment
    from app.models.iris_match import DuplicateAlert
    from app.models.officer import Officer
    from app.models.registration import Registration
    from app.security import hash_password
    from datetime import date

    dist = Path("../frontend/dist").resolve()
    if not (dist / "index.html").is_file():
        raise SystemExit("Build the frontend before running the browser suite.")
    with SessionLocal.begin() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "20261206_0007"
        password_hash = hash_password(os.environ["IRISVOTE_BROWSER_TEST_PASSWORD"])
        for role in ("ADMIN", "REVIEWER", "VIEWER"):
            db.add(Officer(username=role.lower(), full_name=f"Synthetic {role}", role=role, password_hash=password_hash))
        fixtures = [
            Registration(synthetic_voter_id=f"IV-PAGE{i:02}", full_name="Synthetic pagination fixture",
                         date_of_birth=date(1990, 1, 1), address="Fictional address", status="PENDING_REVIEW")
            for i in range(25)
        ]
        db.add_all(fixtures)
        db.flush()
        enrollments = [
            IrisEnrollment(registration_id=row.id, eye_side="right", source="manual", status="PROCESSED",
                           algorithm_version="synthetic-pagination")
            for row in fixtures
        ]
        db.add_all(enrollments)
        db.flush()
        for index, target in enumerate(enrollments[1:]):
            db.add(DuplicateAlert(
                enrollment_id=target.id, candidate_registration_id=fixtures[0].id,
                candidate_enrollment_id=enrollments[0].id, score=0.2, threshold=0.3,
                valid_bits=4096, angular_shift=0, eye_side="right", algorithm_version="synthetic-pagination",
                status="DISMISSED" if index == 0 else "PENDING_REVIEW",
            ))

    @app.get("/")
    @app.get("/register")
    @app.get("/iris-enrollment")
    @app.get("/duplicate-review")
    def shell():
        return FileResponse(dist / "index.html")

    @app.get("/favicon.svg")
    def favicon():
        return FileResponse(dist / "favicon.svg")

    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ["IRISVOTE_BROWSER_TEST_PORT"]), access_log=False)


if __name__ == "__main__":
    main()
