from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import CurrentOfficer, login_rate_limiter, unauthorized
from app.database.session import get_db
from app.models.officer import Officer
from app.schemas.officer import OfficerLoginRequest, OfficerResponse, OfficerTokenResponse
from app.security import (
    dummy_password_hash,
    issue_access_token,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["officer authentication"])


def _officer_response(officer: Officer) -> dict:
    return {
        "id": officer.id,
        "full_name": officer.full_name,
        "username": officer.username,
        "role": officer.role,
        "is_active": officer.is_active,
        "created_at": officer.created_at,
        "updated_at": officer.updated_at,
    }


@router.post("/login", response_model=OfficerTokenResponse)
def login(
    payload: OfficerLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    client_key = request.client.host if request.client else "unknown"
    try:
        _, window = login_rate_limiter.limits()
        limited = login_rate_limiter.is_limited(client_key)
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from None
    if limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(window)},
        )

    officer = db.scalar(
        select(Officer).where(Officer.username == payload.username)
    )
    password_hash = officer.password_hash if officer is not None else dummy_password_hash()
    password_matches = verify_password(payload.password, password_hash)
    if officer is None or not officer.is_active or not password_matches:
        try:
            login_rate_limiter.record_failure(client_key)
        except RuntimeError as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(error),
            ) from None
        raise unauthorized()

    try:
        access_token, expires_at = issue_access_token(officer)
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from None
    login_rate_limiter.clear(client_key)
    return {
        "access_token": access_token,
        "expires_at": expires_at,
        "officer": _officer_response(officer),
    }


@router.get("/me", response_model=OfficerResponse)
def get_me(officer: CurrentOfficer) -> dict:
    return _officer_response(officer)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    officer: CurrentOfficer,
    db: Session = Depends(get_db),
) -> None:
    current = db.scalar(
        select(Officer)
        .where(Officer.id == officer.id)
        .with_for_update()
    )
    if current is None or not current.is_active:
        raise unauthorized()
    current.token_version += 1
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Officer logout could not be completed.",
        ) from None
