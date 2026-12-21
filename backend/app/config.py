import os
import re
from urllib.parse import urlsplit

from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

load_dotenv()

DEVELOPMENT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)
PLACEHOLDER_SECRETS = {
    "change_this_for_local_development",
    "replace_with_a_generated_fernet_key",
    "replace_with_a_generated_random_secret",
}


def get_database_url() -> str:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    try:
        parsed_url = make_url(database_url)
    except (ArgumentError, ValueError):
        raise RuntimeError("DATABASE_URL is invalid.") from None
    if parsed_url.get_backend_name() == "postgresql" and not parsed_url.password:
        raise RuntimeError("DATABASE_URL must include a configured database password.")
    return database_url


def get_runtime_environment() -> str:
    environment = os.getenv("IRISVOTE_ENV", "").strip().lower()
    if not environment:
        raise RuntimeError("IRISVOTE_ENV is not configured.")
    if environment not in {"development", "test", "production"}:
        raise RuntimeError("IRISVOTE_ENV must be development, test, or production.")
    return environment


def get_cors_origins() -> list[str]:
    environment = get_runtime_environment()
    configured_origins = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()
    if not configured_origins:
        return [] if environment == "production" else list(DEVELOPMENT_CORS_ORIGINS)

    origins: list[str] = []
    for origin in configured_origins.split(","):
        origin = origin.strip()
        if not origin or origin == "*":
            raise RuntimeError(
                "CORS_ALLOWED_ORIGINS must contain explicit origins; "
                "wildcards are not allowed."
            )
        try:
            parsed_origin = urlsplit(origin)
            parsed_origin.port
        except ValueError:
            raise RuntimeError(
                "CORS_ALLOWED_ORIGINS must contain valid HTTP or HTTPS origins."
            ) from None
        if (
            parsed_origin.scheme not in {"http", "https"}
            or not parsed_origin.hostname
            or parsed_origin.username is not None
            or parsed_origin.password is not None
            or parsed_origin.path not in {"", "/"}
            or parsed_origin.query
            or parsed_origin.fragment
        ):
            raise RuntimeError(
                "CORS_ALLOWED_ORIGINS must contain valid HTTP or HTTPS origins."
            )
        normalized_origin = origin.rstrip("/")
        if normalized_origin not in origins:
            origins.append(normalized_origin)
    return origins


def _is_placeholder_secret(value: str | None) -> bool:
    return (
        value is None
        or not value.strip()
        or value.strip().lower() in PLACEHOLDER_SECRETS
    )


def get_research_dataset() -> str | None:
    dataset = os.getenv("IRISVOTE_RESEARCH_DATASET", "").strip()
    if dataset and not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", dataset):
        raise RuntimeError("IRISVOTE_RESEARCH_DATASET must be a lowercase dataset code.")
    return dataset or None


def validate_runtime_configuration() -> None:
    environment = get_runtime_environment()
    database_url = get_database_url()

    from app.auth import login_rate_limiter
    from app.security import get_access_token_minutes, get_jwt_secret
    from app.services.iris_enrollments import (
        EncryptionNotConfigured,
        get_template_cipher,
    )
    from app.services.iris_matching import get_matching_threshold

    jwt_secret = get_jwt_secret()
    if environment == "production" and _is_placeholder_secret(jwt_secret):
        raise RuntimeError(
            "OFFICER_JWT_SECRET must not be a development placeholder in production."
        )
    try:
        get_template_cipher()
    except EncryptionNotConfigured:
        raise RuntimeError(
            "IRIS_TEMPLATE_ENCRYPTION_KEY is missing or invalid."
        ) from None

    get_access_token_minutes()
    login_rate_limiter.limits()
    get_matching_threshold()
    get_research_dataset()

    origins = get_cors_origins()
    if environment == "production":
        if not os.getenv("CORS_ALLOWED_ORIGINS", "").strip() or not origins:
            raise RuntimeError("CORS_ALLOWED_ORIGINS is required in production.")
        parsed_database_url = make_url(database_url)
        database_password = parsed_database_url.password
        postgres_password = os.getenv("POSTGRES_PASSWORD")
        if (
            parsed_database_url.get_backend_name() == "postgresql"
            and _is_placeholder_secret(database_password)
        ):
            raise RuntimeError(
                "DATABASE_URL must not use a development placeholder password "
                "in production."
            )
        if postgres_password is not None and _is_placeholder_secret(postgres_password):
            raise RuntimeError(
                "POSTGRES_PASSWORD must not be blank or a development "
                "placeholder in production."
            )
