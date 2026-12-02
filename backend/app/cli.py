import argparse
from getpass import getpass
import os

from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from app.database.session import SessionLocal
from app.models.officer import Officer, OfficerAuditEvent
from app.schemas.officer import OfficerCreateRequest
from app.security import hash_password
from app.services.iris_enrollments import (
    EncryptionNotConfigured,
    get_template_cipher,
    reencrypt_enrollment_templates,
)


def create_initial_admin() -> None:
    with SessionLocal() as db:
        if db.scalar(select(func.count(Officer.id))):
            raise SystemExit(
                "Bootstrap is only available when no officer accounts exist."
            )

    full_name = input("Administrator name: ")
    username = input("Administrator username or email: ")
    password = getpass("Administrator password (12–128 characters): ")
    confirmation = getpass("Confirm administrator password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    try:
        account = OfficerCreateRequest(
            full_name=full_name,
            username=username,
            password=password,
            role="ADMIN",
        )
    except ValidationError as error:
        for issue in error.errors(include_input=False):
            print(issue["msg"])
        raise SystemExit("Administrator account was not created.") from None

    password_hash = hash_password(account.password)
    with SessionLocal.begin() as db:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(text("LOCK TABLE officers IN ACCESS EXCLUSIVE MODE"))
        officer_count = db.scalar(select(func.count(Officer.id))) or 0
        if officer_count:
            raise SystemExit(
                "Bootstrap is only available when no officer accounts exist."
            )
        officer = Officer(
            full_name=account.full_name,
            username=account.username,
            password_hash=password_hash,
            role="ADMIN",
            is_active=True,
        )
        db.add(officer)
        db.flush()
        db.add(
            OfficerAuditEvent(
                actor_officer_id=None,
                target_officer_id=officer.id,
                action="BOOTSTRAP_ADMIN_CREATED",
                new_role="ADMIN",
                new_is_active=True,
            )
        )
        officer_id = officer.id
    print(f"Created initial administrator {account.username} ({officer_id}).")


def rotate_iris_template_key() -> None:
    try:
        get_template_cipher()
    except EncryptionNotConfigured as error:
        raise SystemExit(str(error)) from None

    current_key = os.getenv("IRIS_TEMPLATE_ENCRYPTION_KEY")
    new_key = getpass("New Fernet encryption key: ")
    confirmation = getpass("Confirm new Fernet encryption key: ")
    if new_key != confirmation:
        raise SystemExit("Encryption keys do not match.")
    if new_key == current_key:
        raise SystemExit("The new encryption key must differ from the current key.")

    try:
        with SessionLocal.begin() as db:
            enrollment_count = reencrypt_enrollment_templates(db, new_key)
    except (EncryptionNotConfigured, ValueError) as error:
        raise SystemExit(str(error)) from None
    except SQLAlchemyError:
        raise SystemExit(
            "Key rotation failed due to a database error; no key values or biometric content were displayed."
        ) from None
    print(
        f"Re-encrypted biometric templates for {enrollment_count} enrollment(s). "
        "Update IRIS_TEMPLATE_ENCRYPTION_KEY before restarting the application."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="IrisVote officer administration")
    parser.add_argument(
        "command",
        choices=["create-admin", "rotate-iris-template-key"],
        help="Create the first administrator or rotate the iris template encryption key.",
    )
    args = parser.parse_args()
    if args.command == "create-admin":
        create_initial_admin()
    elif args.command == "rotate-iris-template-key":
        rotate_iris_template_key()


if __name__ == "__main__":
    main()
