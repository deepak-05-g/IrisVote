"""Read projections. Never fetch biometric or provenance columns for reporting."""
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from app.auth import DashboardOfficer
from app.database.session import get_db
from app.database.workflow_lock import lock_workflow
from app.iris_engine.processing import ALGORITHM_VERSION, TEMPLATE_FORMAT_VERSION
from app.models.iris_enrollment import IrisEnrollment as Enrollment
from app.models.iris_match import DuplicateAlert as Alert, DuplicateAlertReview as Review, IrisMatchResult
from app.models.officer import Officer
from app.models.registration import Registration
from app.routes.duplicate_detection import get_officer_dashboard_summary
from app.services.iris_matching import MAX_MATCH_CANDIDATES, get_matching_threshold

router = APIRouter(prefix="/api/v1/workspace", tags=["workspace"])


@router.get("/overview")
def overview(request: Request, officer: DashboardOfficer, db: Session = Depends(get_db)) -> dict:
    counts = get_officer_dashboard_summary(officer, db)
    counts["resolved"] = counts["dismissed_alerts"] + counts["confirmed_potential_duplicate_alerts"]
    processing = dict(db.execute(select(Enrollment.status, func.count()).group_by(Enrollment.status)).all())
    matching = dict(db.execute(select(Enrollment.matching_status, func.count())
                               .where(Enrollment.status == "PROCESSED")
                               .group_by(Enrollment.matching_status)).all())
    reasons = dict(db.execute(select(Enrollment.failure_code, func.count())
                              .where(Enrollment.failure_code.is_not(None)).group_by(Enrollment.failure_code)).all())
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=13)
    day = (cast(func.timezone("UTC", Registration.created_at), Date)
           if db.get_bind().dialect.name == "postgresql" else func.date(Registration.created_at))
    totals = {str(date): n for date, n in db.execute(
        select(day, func.count()).where(Registration.created_at >= datetime.combine(
            start, datetime.min.time(), tzinfo=timezone.utc)).group_by(day))}
    dates = [(start + timedelta(days=i)).isoformat() for i in range(14)]
    recent = []
    if officer.role != "VIEWER":
        recent = db.execute(select(Registration.id, Registration.synthetic_voter_id, Registration.created_at)
                            .order_by(Registration.id.desc()).limit(5)).mappings().all()
    alerts = db.execute(select(Alert.id, Alert.enrollment_id, Alert.status, Alert.created_at, Alert.score,
                               Alert.eye_side, Alert.candidate_registration_id)
                        .where(Alert.superseded_at.is_(None)).order_by(Alert.id.desc()).limit(5)).mappings().all()
    return {
        "counts": counts, "processing": processing, "matching": matching, "failures": reasons,
        "comparisons": db.scalar(select(func.count(IrisMatchResult.id))),
        "trend": [{"date": date, "count": totals.get(date, 0)} for date in dates],
        "recent": [dict(row) for row in recent], "alerts": [dict(row) for row in alerts],
        "algorithm": ALGORITHM_VERSION, "format": TEMPLATE_FORMAT_VERSION,
        "threshold": get_matching_threshold(), "gallery_limit": MAX_MATCH_CANDIDATES,
        "database": db.get_bind().dialect.name, "disposable": getattr(request.app.state, "disposable", False),
    }


@router.get("/reviews")
def review_events(
    _officer: DashboardOfficer,
    before_id: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 21,
    db: Session = Depends(get_db),
) -> list[dict]:
    lock_workflow(db, read_only=True)
    query = (select(Review.id, Review.alert_id, Review.previous_status, Review.new_status, Review.note,
                    Review.created_at, Officer.full_name.label("reviewer"))
             .outerjoin(Officer, Officer.id == Review.reviewer_officer_id))
    if before_id:
        query = query.where(Review.id < before_id)
    return [dict(row) for row in db.execute(query.order_by(Review.id.desc()).limit(limit)).mappings()]
