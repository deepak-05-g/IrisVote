from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import require_reviewer
from app.database.session import get_db
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, DuplicateAlertReview, IrisMatchResult
from app.models.registration import Registration
from app.schemas.duplicate_detection import (
    DuplicateAlertDetail,
    DuplicateAlertResponse,
    DuplicateAlertReviewEvent,
    DuplicateAlertReviewRequest,
    MatchRunResponse,
    MatchingStatusResponse,
    RankedCandidateResponse,
    RankedCandidatesResponse,
    ReviewStatus,
)
from app.services.iris_matching import (
    MatchingFailure,
    ranked_candidate_results,
    run_1n_matching,
)

router = APIRouter(tags=["duplicate detection"])
Reviewer = Annotated[str, Depends(require_reviewer)]


def _matching_response(db: Session, enrollment_id: int) -> dict:
    enrollment = db.get(IrisEnrollment, enrollment_id)
    if enrollment is None:
        raise HTTPException(status_code=404, detail="Iris enrollment was not found.")
    complete = enrollment.matching_status in {"MATCHED_REVIEW_REQUIRED", "NO_POTENTIAL_MATCH"}
    comparisons = (
        db.scalar(
            select(func.count(IrisMatchResult.id)).where(
                IrisMatchResult.query_enrollment_id == enrollment_id
            )
        )
        or 0
    ) if complete else 0
    potential_matches = (
        db.scalar(
            select(func.count(func.distinct(IrisEnrollment.registration_id)))
            .join(
                IrisMatchResult,
                IrisMatchResult.candidate_enrollment_id == IrisEnrollment.id,
            )
            .where(
                IrisMatchResult.query_enrollment_id == enrollment_id,
                IrisMatchResult.potential_match.is_(True),
            )
        )
        or 0
    ) if complete else 0
    return {
        "enrollment_id": enrollment_id,
        "matching_status": enrollment.matching_status,
        "matching_failure_code": enrollment.matching_failure_code,
        "comparison_count": comparisons,
        "potential_match_count": potential_matches,
    }


def _registration_record(registration: Registration) -> dict:
    return {
        "id": registration.id,
        "synthetic_voter_id": registration.synthetic_voter_id,
        "full_name": registration.full_name,
        "status": registration.status,
    }


def _alert_response(db: Session, alert: DuplicateAlert) -> dict:
    query_enrollment = db.get(IrisEnrollment, alert.enrollment_id)
    query_registration = (
        db.get(Registration, query_enrollment.registration_id) if query_enrollment else None
    )
    candidate_registration = db.get(Registration, alert.candidate_registration_id)
    if query_enrollment is None or query_registration is None or candidate_registration is None:
        raise HTTPException(status_code=404, detail="Duplicate alert records are incomplete.")
    return {
        "id": alert.id,
        "enrollment_id": alert.enrollment_id,
        "candidate_registration_id": alert.candidate_registration_id,
        "candidate_enrollment_id": alert.candidate_enrollment_id,
        "query_registration": _registration_record(query_registration),
        "candidate_registration": _registration_record(candidate_registration),
        "score": alert.score,
        "threshold": alert.threshold,
        "valid_bits": alert.valid_bits,
        "angular_shift": alert.angular_shift,
        "eye_side": alert.eye_side,
        "status": alert.status,
        "algorithm_version": alert.algorithm_version,
        "review_note": alert.review_note,
        "reviewed_by": alert.reviewed_by,
        "reviewed_at": alert.reviewed_at,
        "created_at": alert.created_at,
    }


@router.post(
    "/api/v1/iris-enrollments/{enrollment_id}/match",
    response_model=MatchRunResponse,
)
def trigger_matching(
    enrollment_id: int,
    _reviewer: Reviewer,
    db: Session = Depends(get_db),
) -> dict:
    try:
        run_1n_matching(db, enrollment_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Iris enrollment was not found.") from None
    except MatchingFailure as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Matching could not be completed.") from None
    outcome = _matching_response(db, enrollment_id)
    outcome["ranked_candidates"] = ranked_candidate_results(db, enrollment_id)
    return outcome


@router.get(
    "/api/v1/iris-enrollments/{enrollment_id}/matching-status",
    response_model=MatchingStatusResponse,
)
def get_matching_status(
    enrollment_id: int,
    _reviewer: Reviewer,
    db: Session = Depends(get_db),
) -> dict:
    return _matching_response(db, enrollment_id)


@router.get(
    "/api/v1/iris-enrollments/{enrollment_id}/matches",
    response_model=RankedCandidatesResponse,
)
def get_ranked_candidates(
    enrollment_id: int,
    _reviewer: Reviewer,
    db: Session = Depends(get_db),
) -> dict:
    if db.get(IrisEnrollment, enrollment_id) is None:
        raise HTTPException(status_code=404, detail="Iris enrollment was not found.")
    return {"results": ranked_candidate_results(db, enrollment_id)}


@router.get(
    "/api/v1/duplicate-alerts",
    response_model=list[DuplicateAlertResponse],
)
def list_duplicate_alerts(
    _reviewer: Reviewer,
    alert_status: Annotated[ReviewStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
) -> list[dict]:
    query = select(DuplicateAlert).order_by(DuplicateAlert.created_at.desc(), DuplicateAlert.id.desc())
    if alert_status:
        query = query.where(DuplicateAlert.status == alert_status)
    alerts = db.scalars(query.offset(offset).limit(limit)).all()
    return [_alert_response(db, alert) for alert in alerts]


@router.get(
    "/api/v1/duplicate-alerts/{alert_id}",
    response_model=DuplicateAlertDetail,
)
def get_duplicate_alert(
    alert_id: int,
    _reviewer: Reviewer,
    db: Session = Depends(get_db),
) -> dict:
    alert = db.get(DuplicateAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Duplicate alert was not found.")
    response = _alert_response(db, alert)
    history = db.scalars(
        select(DuplicateAlertReview)
        .where(DuplicateAlertReview.alert_id == alert_id)
        .order_by(DuplicateAlertReview.created_at, DuplicateAlertReview.id)
    ).all()
    response["review_history"] = [
        {
            "id": event.id,
            "previous_status": event.previous_status,
            "new_status": event.new_status,
            "note": event.note,
            "reviewer_id": event.reviewer_id,
            "created_at": event.created_at,
        }
        for event in history
    ]
    return response


@router.patch(
    "/api/v1/duplicate-alerts/{alert_id}/review",
    response_model=DuplicateAlertDetail,
)
def review_duplicate_alert(
    alert_id: int,
    payload: DuplicateAlertReviewRequest,
    reviewer_id: Reviewer,
    db: Session = Depends(get_db),
) -> dict:
    alert = db.get(DuplicateAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Duplicate alert was not found.")
    previous_status = alert.status
    alert.status = payload.status
    alert.review_note = payload.note
    alert.reviewed_by = reviewer_id
    alert.reviewed_at = datetime.now(timezone.utc)
    db.add(
        DuplicateAlertReview(
            alert_id=alert.id,
            previous_status=previous_status,
            new_status=payload.status,
            note=payload.note,
            reviewer_id=reviewer_id,
        )
    )
    try:
        db.commit()
        db.refresh(alert)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Review decision could not be saved.") from None
    return get_duplicate_alert(alert.id, reviewer_id, db)
