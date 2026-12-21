from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import AdminOfficer, lock_officer_write
from app.database.session import get_db
from app.models.biometric_audit import (
    BiometricDeletionAlertArchive,
    BiometricDeletionEvent,
    BiometricDeletionReviewArchive,
)
from app.schemas.biometric_data import (
    BiometricDeletionAlertArchiveResponse,
    BiometricDeletionEventDetailResponse,
    BiometricDeletionEventResponse,
    BiometricDeletionRequest,
    BiometricDeletionReviewArchiveResponse,
)
from app.services.biometric_deletion import delete_enrollment_biometric_data

router = APIRouter(tags=["biometric data"])


def _event_response(event: BiometricDeletionEvent) -> dict:
    return {
        "id": event.id,
        "action": event.action,
        "enrollment_reference": event.enrollment_reference,
        "registration_reference": event.registration_reference,
        "officer_id": event.officer_id,
        "officer_name": event.officer_name,
        "affected_alert_count": event.affected_alert_count,
        "preserved_review_count": event.preserved_review_count,
        "created_at": event.created_at,
    }


@router.delete(
    "/api/v1/iris-enrollments/{enrollment_id}/biometric-data",
    response_model=BiometricDeletionEventResponse,
)
def delete_iris_enrollment_biometric_data(
    enrollment_id: Annotated[int, Path(ge=1)],
    payload: BiometricDeletionRequest,
    officer: AdminOfficer,
    db: Session = Depends(get_db),
) -> dict:
    if payload.confirmation != f"DELETE {enrollment_id}":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Confirmation must exactly match DELETE {enrollment_id}.",
        )
    try:
        lock_officer_write(db, officer)
        result = delete_enrollment_biometric_data(db, enrollment_id, officer)
        response = _event_response(result.event)
        db.commit()
    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Iris enrollment was not found or was already deleted.",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Biometric data deletion could not be completed.",
        ) from None
    return response


@router.get(
    "/api/v1/biometric-deletion-events",
    response_model=list[BiometricDeletionEventResponse],
)
def list_biometric_deletion_events(
    _officer: AdminOfficer,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    before_id: int | None = Query(default=None, ge=1, le=2147483647),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = select(BiometricDeletionEvent)
    if before_id is not None:
        query = query.where(BiometricDeletionEvent.id < before_id)
    events = db.scalars(
        query.order_by(BiometricDeletionEvent.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [_event_response(event) for event in events]


@router.get(
    "/api/v1/biometric-deletion-events/{event_id}",
    response_model=BiometricDeletionEventDetailResponse,
)
def get_biometric_deletion_event(
    event_id: Annotated[int, Path(ge=1)],
    _officer: AdminOfficer,
    db: Session = Depends(get_db),
) -> dict:
    event = db.get(BiometricDeletionEvent, event_id)
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Biometric deletion event was not found.",
        )
    alerts = db.scalars(
        select(BiometricDeletionAlertArchive)
        .where(BiometricDeletionAlertArchive.deletion_event_id == event_id)
        .order_by(BiometricDeletionAlertArchive.alert_reference)
    ).all()
    reviews = db.scalars(
        select(BiometricDeletionReviewArchive)
        .where(BiometricDeletionReviewArchive.deletion_event_id == event_id)
        .order_by(BiometricDeletionReviewArchive.review_reference)
    ).all()
    return {
        **_event_response(event),
        "affected_alerts": [
            BiometricDeletionAlertArchiveResponse.model_validate(
                alert, from_attributes=True
            ).model_dump()
            for alert in alerts
        ],
        "preserved_reviews": [
            BiometricDeletionReviewArchiveResponse.model_validate(
                review, from_attributes=True
            ).model_dump()
            for review in reviews
        ],
    }
