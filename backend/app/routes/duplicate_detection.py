from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import DashboardOfficer, ReviewOfficer, lock_officer_write
from app.database.session import get_db
from app.database.workflow_lock import lock_workflow
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, DuplicateAlertReview, IrisMatchResult
from app.models.officer import Officer
from app.models.registration import Registration
from app.routes.biometric_work import biometric_work_slot
from app.schemas.duplicate_detection import (
    AlertSort,
    DuplicateAlertDetail,
    DuplicateAlertResponse,
    DuplicateAlertReviewEvent,
    DuplicateAlertReviewRequest,
    MatchRunResponse,
    MatchingStatusResponse,
    OfficerDashboardSummary,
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

ALLOWED_REVIEW_TRANSITIONS = {
    "PENDING_REVIEW": {"UNDER_REVIEW", "DISMISSED", "ESCALATED"},
    "UNDER_REVIEW": {"CONFIRMED_POTENTIAL_DUPLICATE", "DISMISSED", "ESCALATED"},
    "ESCALATED": {"UNDER_REVIEW", "CONFIRMED_POTENTIAL_DUPLICATE", "DISMISSED"},
    "CONFIRMED_POTENTIAL_DUPLICATE": set(),
    "DISMISSED": set(),
}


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
    ) if complete else (enrollment.failed_comparison_count or 0)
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
        "algorithm_version": enrollment.algorithm_version,
        "template_format_version": enrollment.template_format_version,
    }


def _registration_record(registration: Registration) -> dict:
    return {
        "id": registration.id,
        "synthetic_voter_id": registration.synthetic_voter_id,
        "full_name": registration.full_name,
        "status": registration.status,
        "created_at": registration.created_at,
    }


def _enrollment_record(enrollment: IrisEnrollment) -> dict:
    return {
        "id": enrollment.id,
        "eye_side": enrollment.eye_side,
        "processing_status": enrollment.status,
        "matching_status": enrollment.matching_status,
        "algorithm_version": enrollment.algorithm_version,
        "template_format_version": enrollment.template_format_version,
        "created_at": enrollment.created_at,
    }


def _alert_response(
    db: Session,
    alert: DuplicateAlert,
    registrations: dict[int, Registration] | None = None,
    enrollments: dict[int, IrisEnrollment] | None = None,
) -> dict:
    query_enrollment = (
        enrollments.get(alert.enrollment_id)
        if enrollments is not None
        else db.get(IrisEnrollment, alert.enrollment_id)
    )
    candidate_enrollment = (
        enrollments.get(alert.candidate_enrollment_id)
        if enrollments is not None
        else db.get(IrisEnrollment, alert.candidate_enrollment_id)
    )
    query_registration = (
        (
            registrations.get(query_enrollment.registration_id)
            if registrations is not None
            else db.get(Registration, query_enrollment.registration_id)
        )
        if query_enrollment
        else None
    )
    candidate_registration = (
        registrations.get(alert.candidate_registration_id)
        if registrations is not None
        else db.get(Registration, alert.candidate_registration_id)
    )
    if (
        query_enrollment is None
        or candidate_enrollment is None
        or query_registration is None
        or candidate_registration is None
        or candidate_enrollment.registration_id != alert.candidate_registration_id
    ):
        raise HTTPException(status_code=404, detail="Duplicate alert records are incomplete.")
    return {
        "id": alert.id,
        "revision": alert.revision,
        "superseded_at": alert.superseded_at,
        "enrollment_id": alert.enrollment_id,
        "candidate_registration_id": alert.candidate_registration_id,
        "candidate_enrollment_id": alert.candidate_enrollment_id,
        "query_registration": _registration_record(query_registration),
        "candidate_registration": _registration_record(candidate_registration),
        "query_enrollment": _enrollment_record(query_enrollment),
        "candidate_enrollment": _enrollment_record(candidate_enrollment),
        "score": alert.score,
        "threshold": alert.threshold,
        "valid_bits": alert.valid_bits,
        "angular_shift": alert.angular_shift,
        "eye_side": alert.eye_side,
        "status": alert.status,
        "algorithm_version": alert.algorithm_version,
        "template_format_version": alert.template_format_version,
        "review_note": alert.review_note,
        "reviewed_by": alert.reviewed_by,
        "reviewed_at": alert.reviewed_at,
        "created_at": alert.created_at,
    }


@router.get(
    "/api/v1/officer-dashboard/summary",
    response_model=OfficerDashboardSummary,
)
def get_officer_dashboard_summary(
    _officer: DashboardOfficer,
    db: Session = Depends(get_db),
) -> dict[str, int]:
    lock_workflow(db, read_only=True)
    total_registrations = db.scalar(select(func.count(Registration.id))) or 0
    total_iris_enrollments = db.scalar(select(func.count(IrisEnrollment.id))) or 0
    status_counts = dict(
        db.execute(
            select(DuplicateAlert.status, func.count(DuplicateAlert.id))
            .where(DuplicateAlert.superseded_at.is_(None)).group_by(
                DuplicateAlert.status
            )
        ).all()
    )
    return {
        "total_registrations": total_registrations,
        "total_iris_enrollments": total_iris_enrollments,
        "total_duplicate_alerts": sum(status_counts.values()),
        "pending_review_alerts": status_counts.get("PENDING_REVIEW", 0),
        "under_review_alerts": status_counts.get("UNDER_REVIEW", 0),
        "dismissed_alerts": status_counts.get("DISMISSED", 0),
        "escalated_alerts": status_counts.get("ESCALATED", 0),
        "confirmed_potential_duplicate_alerts": status_counts.get(
            "CONFIRMED_POTENTIAL_DUPLICATE", 0
        ),
    }


@router.post(
    "/api/v1/iris-enrollments/{enrollment_id}/match",
    response_model=MatchRunResponse,
)
def trigger_matching(
    enrollment_id: int,
    officer: ReviewOfficer,
    db: Session = Depends(get_db),
) -> dict:
    try:
        with biometric_work_slot():
            lock_officer_write(db, officer)
            run_1n_matching(db, enrollment_id)
            outcome = _matching_response(db, enrollment_id)
            outcome["ranked_candidates"] = ranked_candidate_results(db, enrollment_id)
            db.commit()
    except LookupError:
        raise HTTPException(status_code=404, detail="Iris enrollment was not found.") from None
    except MatchingFailure as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Matching could not be completed.") from None
    return outcome


@router.get(
    "/api/v1/iris-enrollments/{enrollment_id}/matching-status",
    response_model=MatchingStatusResponse,
)
def get_matching_status(
    enrollment_id: int,
    _officer: DashboardOfficer,
    db: Session = Depends(get_db),
) -> dict:
    lock_workflow(db, read_only=True)
    return _matching_response(db, enrollment_id)


@router.get(
    "/api/v1/iris-enrollments/{enrollment_id}/matches",
    response_model=RankedCandidatesResponse,
)
def get_ranked_candidates(
    enrollment_id: int,
    _officer: DashboardOfficer,
    db: Session = Depends(get_db),
) -> dict:
    lock_workflow(db, read_only=True)
    if db.get(IrisEnrollment, enrollment_id) is None:
        raise HTTPException(status_code=404, detail="Iris enrollment was not found.")
    return {"results": ranked_candidate_results(db, enrollment_id)}


@router.get(
    "/api/v1/duplicate-alerts",
    response_model=list[DuplicateAlertResponse],
)
def list_duplicate_alerts(
    _officer: DashboardOfficer,
    alert_status: Annotated[ReviewStatus | None, Query(alias="status")] = None,
    sort_by: AlertSort = "newest",
    search: Annotated[str, Query(max_length=12, pattern=r"^(?:[A-Za-z0-9-]{0,9}|[AE]-[0-9]{1,10})$")] = "",
    eye: Annotated[str, Query(pattern="^(left|right)?$")] = "",
    current_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    before_id: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
    db: Session = Depends(get_db),
) -> list[dict]:
    lock_workflow(db, read_only=True)
    query = select(DuplicateAlert)
    if current_only:
        query = query.where(DuplicateAlert.superseded_at.is_(None))
    if eye:
        query = query.where(DuplicateAlert.eye_side == eye)
    if search.startswith(("A-", "E-")) and search[2:].isdigit():
        field = DuplicateAlert.id if search[0] == "A" else DuplicateAlert.enrollment_id
        query = query.where(field == min(int(search[2:]), 2147483648))
    elif search:
        ids = select(Registration.id).where(Registration.synthetic_voter_id.contains(search.upper()))
        queries = select(IrisEnrollment.id).where(IrisEnrollment.registration_id.in_(ids))
        conditions = [DuplicateAlert.candidate_registration_id.in_(ids), DuplicateAlert.enrollment_id.in_(queries)]
        if search.isdigit() and int(search) <= 2147483647:
            conditions.extend([DuplicateAlert.id == int(search), DuplicateAlert.enrollment_id == int(search)])
        query = query.where(or_(*conditions))
    if alert_status:
        query = query.where(DuplicateAlert.status == alert_status)
    if before_id is not None:
        anchor = db.get(DuplicateAlert, before_id)
        if anchor is None:
            raise HTTPException(status_code=409, detail="The queue changed. Return to its first page.")
        older = or_(
            DuplicateAlert.created_at < anchor.created_at,
            and_(DuplicateAlert.created_at == anchor.created_at, DuplicateAlert.id < anchor.id),
        )
        query = query.where(or_(DuplicateAlert.score > anchor.score, and_(DuplicateAlert.score == anchor.score, older))
                            if sort_by == "lowest_distance" else older)
    if sort_by == "lowest_distance":
        query = query.order_by(
            DuplicateAlert.score.asc(),
            DuplicateAlert.created_at.desc(),
            DuplicateAlert.id.desc(),
        )
    else:
        query = query.order_by(DuplicateAlert.created_at.desc(), DuplicateAlert.id.desc())
    alerts = db.scalars(query.offset(offset).limit(limit)).all()
    if not alerts:
        return []

    enrollment_ids = {
        enrollment_id
        for alert in alerts
        for enrollment_id in (alert.enrollment_id, alert.candidate_enrollment_id)
    }
    enrollments = {
        enrollment.id: enrollment
        for enrollment in db.scalars(
            select(IrisEnrollment).where(IrisEnrollment.id.in_(enrollment_ids))
        ).all()
    }
    registration_ids = {alert.candidate_registration_id for alert in alerts}
    registration_ids.update(enrollment.registration_id for enrollment in enrollments.values())
    registrations = {
        registration.id: registration
        for registration in db.scalars(
            select(Registration).where(Registration.id.in_(registration_ids))
        ).all()
    }
    return [
        _alert_response(db, alert, registrations=registrations, enrollments=enrollments)
        for alert in alerts
    ]


@router.get(
    "/api/v1/duplicate-alerts/{alert_id}",
    response_model=DuplicateAlertDetail,
)
def get_duplicate_alert(
    alert_id: int,
    _officer: DashboardOfficer,
    db: Session = Depends(get_db),
    history_limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    history_before_id: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
) -> dict:
    lock_workflow(db, read_only=True)
    alert = db.get(DuplicateAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Duplicate alert was not found.")
    response = _alert_response(db, alert)
    history_query = select(DuplicateAlertReview).where(DuplicateAlertReview.alert_id == alert_id)
    if history_before_id is not None:
        history_query = history_query.where(DuplicateAlertReview.id < history_before_id)
    if history_limit is not None:
        history = list(reversed(db.scalars(history_query.order_by(DuplicateAlertReview.id.desc()).limit(history_limit)).all()))
    else:
        history = db.scalars(history_query.order_by(DuplicateAlertReview.created_at, DuplicateAlertReview.id)).all()
    reviewer_ids = {
        event.reviewer_officer_id for event in history if event.reviewer_officer_id
    }
    reviewers = {
        officer.id: officer.full_name
        for officer in db.scalars(
            select(Officer).where(Officer.id.in_(reviewer_ids))
        ).all()
    } if reviewer_ids else {}
    response["review_history"] = [
        {
            "id": event.id,
            "previous_status": event.previous_status,
            "new_status": event.new_status,
            "decision": event.new_status,
            "note": event.note,
            "reviewer_id": event.reviewer_officer_id or event.reviewer_id,
            "reviewer_name": reviewers.get(event.reviewer_officer_id),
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
    officer: ReviewOfficer,
    db: Session = Depends(get_db),
    history_limit: Annotated[int | None, Query(ge=1, le=200)] = None,
) -> dict:
    lock_officer_write(db, officer)
    alert = db.scalar(
        select(DuplicateAlert)
        .where(DuplicateAlert.id == alert_id)
        .with_for_update()
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Duplicate alert was not found.")
    previous_status = alert.status
    if alert.superseded_at is not None or alert.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="This alert changed. Reload its evidence before saving your review.")
    if payload.expected_status is not None and payload.expected_status != previous_status:
        raise HTTPException(
            status_code=409,
            detail="Alert status changed since it was loaded. Reload before updating.",
        )
    if (
        payload.status != previous_status
        and payload.status not in ALLOWED_REVIEW_TRANSITIONS[previous_status]
    ):
        raise HTTPException(
            status_code=409,
            detail=f"Alert cannot move from {previous_status} to {payload.status}.",
        )
    alert.status = payload.status
    alert.revision += 1
    alert.review_note = payload.note
    alert.reviewed_by = officer.id
    alert.reviewed_at = datetime.now(timezone.utc)
    db.add(
        DuplicateAlertReview(
            alert_id=alert.id,
            previous_status=previous_status,
            new_status=payload.status,
            note=payload.note,
            reviewer_id=officer.id,
            reviewer_officer_id=officer.id,
        )
    )
    try:
        db.flush()
        response = get_duplicate_alert(alert_id, officer, db, history_limit)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Review decision could not be saved.") from None
    return response
