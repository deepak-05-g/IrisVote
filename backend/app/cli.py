import argparse
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import func, select, text

from app.database.session import SessionLocal
from app.models.officer import Officer, OfficerAuditEvent
from app.schemas.officer import OfficerCreateRequest
from app.security import hash_password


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


def main() -> None:
    parser = argparse.ArgumentParser(description="IrisVote officer administration")
    parser.add_argument(
        "command",
        choices=["create-admin"],
        help="Create the first administrator using hidden password prompts.",
    )
    args = parser.parse_args()
    if args.command == "create-admin":
        create_initial_admin()


if __name__ == "__main__":
    main()
