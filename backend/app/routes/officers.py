from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import AdminOfficer, lock_officer_write
from app.database.session import get_db
from app.models.officer import Officer, OfficerAuditEvent
from app.schemas.officer import (
    OfficerAuditEventResponse,
    OfficerCreateRequest,
    OfficerResponse,
    OfficerUpdateRequest,
)
from app.security import hash_password

router = APIRouter(prefix="/api/v1/officers", tags=["officer administration"])


def _officer_response(officer: Officer) -> dict:
    return {
        "id": officer.id,
        "full_name": officer.full_name,
        "username": officer.username,
        "role": officer.role,
        "is_active": officer.is_active,
        "created_at": officer.created_at,
        "updated_at": officer.updated_at,
        "revision": officer.token_version,
    }


def _audit_response(event: OfficerAuditEvent) -> dict:
    return {
        "id": event.id,
        "actor_officer_id": event.actor_officer_id,
        "target_officer_id": event.target_officer_id,
        "action": event.action,
        "previous_role": event.previous_role,
        "new_role": event.new_role,
        "previous_is_active": event.previous_is_active,
        "new_is_active": event.new_is_active,
        "created_at": event.created_at,
    }


@router.get("", response_model=list[OfficerResponse])
def list_officers(
    _admin: AdminOfficer,
    db: Session = Depends(get_db),
) -> list[dict]:
    officers = db.scalars(select(Officer).order_by(Officer.username)).all()
    return [_officer_response(officer) for officer in officers]


@router.get("/audit-events", response_model=list[OfficerAuditEventResponse])
def list_officer_audit_events(
    _admin: AdminOfficer,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    before_id: int | None = Query(default=None, ge=1, le=2147483647),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = select(OfficerAuditEvent)
    if before_id is not None:
        query = query.where(OfficerAuditEvent.id < before_id)
    events = db.scalars(
        query.order_by(OfficerAuditEvent.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_audit_response(event) for event in events]


@router.post("", response_model=OfficerResponse, status_code=status.HTTP_201_CREATED)
def create_officer(
    payload: OfficerCreateRequest,
    actor: AdminOfficer,
    db: Session = Depends(get_db),
) -> dict:
    lock_officer_write(db, actor)
    officer = Officer(
        full_name=payload.full_name,
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(officer)
    try:
        db.flush()
        db.add(
            OfficerAuditEvent(
                actor_officer_id=actor.id,
                target_officer_id=officer.id,
                action="OFFICER_CREATED",
                new_role=officer.role,
                new_is_active=officer.is_active,
            )
        )
        response = _officer_response(officer)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An officer with that username already exists.",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Officer account could not be created.",
        ) from None
    return response


@router.patch("/{officer_id}", response_model=OfficerResponse)
def update_officer(
    officer_id: str,
    payload: OfficerUpdateRequest,
    actor: AdminOfficer,
    db: Session = Depends(get_db),
) -> dict:
    changes = payload.model_fields_set - {"expected_revision"}
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide a role or account status change.",
        )
    if ("role" in changes and payload.role is None) or (
        "is_active" in changes and payload.is_active is None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Role and account status cannot be null.",
        )

    lock_officer_write(db, actor)
    locked_officers = db.scalars(
        select(Officer).order_by(Officer.id).with_for_update()
    ).all()
    target = next((officer for officer in locked_officers if officer.id == officer_id), None)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Officer account was not found.",
        )
    if target.token_version != payload.expected_revision:
        raise HTTPException(status_code=409, detail="This account changed. Reload the account list before editing.")

    next_role = payload.role if "role" in changes else target.role
    next_is_active = payload.is_active if "is_active" in changes else target.is_active
    role_changed = next_role != target.role
    status_changed = next_is_active != target.is_active
    if not role_changed and not status_changed:
        return _officer_response(target)

    if target.id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An administrator cannot change their own role or account status.",
        )

    if (
        target.role == "ADMIN"
        and target.is_active
        and (next_role != "ADMIN" or not next_is_active)
    ):
        active_admins = sum(
            officer.role == "ADMIN" and officer.is_active
            for officer in locked_officers
        )
        if active_admins <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The last active administrator cannot be demoted or deactivated.",
            )

    previous_role = target.role
    previous_is_active = target.is_active
    if role_changed:
        target.role = next_role
        db.add(
            OfficerAuditEvent(
                actor_officer_id=actor.id,
                target_officer_id=target.id,
                action="ROLE_CHANGED",
                previous_role=previous_role,
                new_role=next_role,
                previous_is_active=previous_is_active,
                new_is_active=next_is_active,
            )
        )
    if status_changed:
        target.is_active = next_is_active
        db.add(
            OfficerAuditEvent(
                actor_officer_id=actor.id,
                target_officer_id=target.id,
                action="ACTIVATED" if next_is_active else "DEACTIVATED",
                previous_role=previous_role,
                new_role=next_role,
                previous_is_active=previous_is_active,
                new_is_active=next_is_active,
            )
        )
    target.token_version += 1
    try:
        db.flush()
        db.refresh(target)
        response = _officer_response(target)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Officer account changes could not be saved.",
        ) from None
    return response
