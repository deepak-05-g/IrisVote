from datetime import datetime, timedelta, timezone
import os
import secrets
from typing import Any
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.config import PLACEHOLDER_SECRETS
from app.models.officer import Officer

password_hasher = PasswordHasher()
_dummy_password_hash = password_hasher.hash(secrets.token_urlsafe(32))
JWT_ISSUER = "irisvote"


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def dummy_password_hash() -> str:
    return _dummy_password_hash


def get_jwt_secret() -> str:
    secret = os.getenv("OFFICER_JWT_SECRET", "")
    if (
        len(secret.encode("utf-8")) < 32
        or secret.strip().lower() in PLACEHOLDER_SECRETS
    ):
        raise RuntimeError(
            "OFFICER_JWT_SECRET must contain at least 32 bytes of generated secret material."
        )
    return secret


def get_access_token_minutes() -> int:
    try:
        minutes = int(os.getenv("OFFICER_ACCESS_TOKEN_MINUTES", "15"))
    except ValueError as error:
        raise RuntimeError("OFFICER_ACCESS_TOKEN_MINUTES must be an integer.") from error
    if not 1 <= minutes <= 60:
        raise RuntimeError("OFFICER_ACCESS_TOKEN_MINUTES must be between 1 and 60.")
    return minutes


def issue_access_token(officer: Officer) -> tuple[str, datetime]:
    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(minutes=get_access_token_minutes())
    payload: dict[str, Any] = {
        "iss": JWT_ISSUER,
        "sub": officer.id,
        "iat": issued_at,
        "exp": expires_at,
        "jti": str(uuid4()),
        "ver": officer.token_version,
        "token_type": "access",
    }
    token = jwt.encode(payload, get_jwt_secret(), algorithm="HS256")
    return token, expires_at


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        get_jwt_secret(),
        algorithms=["HS256"],
        issuer=JWT_ISSUER,
        options={
            "require": ["exp", "iat", "iss", "jti", "sub", "token_type", "ver"],
        },
    )
