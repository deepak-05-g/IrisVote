from dataclasses import dataclass

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.models.biometric_audit import (
    BiometricDeletionAlertArchive,
    BiometricDeletionEvent,
    BiometricDeletionReviewArchive,
)
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, DuplicateAlertReview, IrisMatchResult
from app.models.officer import Officer


@dataclass(frozen=True)
class BiometricDeletionResult:
    event: BiometricDeletionEvent


def delete_enrollment_biometric_data(
    db: Session,
    enrollment_id: int,
    officer: Officer,
) -> BiometricDeletionResult:
    enrollment = db.scalar(
        select(IrisEnrollment)
        .where(IrisEnrollment.id == enrollment_id)
        .with_for_update()
    )
    if enrollment is None:
        raise LookupError("Iris enrollment was not found.")

    alerts = db.scalars(
        select(DuplicateAlert)
        .where(
            or_(
                DuplicateAlert.enrollment_id == enrollment_id,
                DuplicateAlert.candidate_enrollment_id == enrollment_id,
            )
        )
        .order_by(DuplicateAlert.id)
        .with_for_update()
    ).all()
    alert_ids = [alert.id for alert in alerts]
    reviews = (
        db.scalars(
            select(DuplicateAlertReview)
            .where(DuplicateAlertReview.alert_id.in_(alert_ids))
            .order_by(DuplicateAlertReview.id)
            .with_for_update()
        ).all()
        if alert_ids
        else []
    )

    event = BiometricDeletionEvent(
        enrollment_reference=enrollment.id,
        registration_reference=enrollment.registration_id,
        officer_id=officer.id,
        officer_name=officer.full_name,
        affected_alert_count=len(alerts),
        preserved_review_count=len(reviews),
    )
    db.add(event)
    db.flush()

    db.add_all(
        [
            BiometricDeletionAlertArchive(
                deletion_event_id=event.id,
                alert_reference=alert.id,
                candidate_registration_reference=alert.candidate_registration_id,
                status=alert.status,
                review_note=alert.review_note,
                reviewed_by=alert.reviewed_by,
                reviewed_at=alert.reviewed_at,
                alert_created_at=alert.created_at,
            )
            for alert in alerts
        ]
    )
    db.add_all(
        [
            BiometricDeletionReviewArchive(
                deletion_event_id=event.id,
                alert_reference=review.alert_id,
                review_reference=review.id,
                previous_status=review.previous_status,
                new_status=review.new_status,
                note=review.note,
                reviewer_id=review.reviewer_officer_id or review.reviewer_id,
                created_at=review.created_at,
            )
            for review in reviews
        ]
    )
    db.flush()

    affected_queries = select(IrisMatchResult.query_enrollment_id).where(
        IrisMatchResult.candidate_enrollment_id == enrollment_id
    )
    db.execute(
        update(IrisEnrollment)
        .where(
            IrisEnrollment.id != enrollment_id,
            IrisEnrollment.status == "PROCESSED",
            or_(
                IrisEnrollment.id.in_(affected_queries),
                IrisEnrollment.id.in_({alert.enrollment_id for alert in alerts}),
            ),
        )
        .values(matching_status="ENROLLED", matching_failure_code=None, failed_comparison_count=None)
    )
    if alert_ids:
        db.execute(
            delete(DuplicateAlertReview).where(DuplicateAlertReview.alert_id.in_(alert_ids))
        )
        db.execute(delete(DuplicateAlert).where(DuplicateAlert.id.in_(alert_ids)))
    db.execute(
        delete(IrisMatchResult).where(
            or_(
                IrisMatchResult.query_enrollment_id == enrollment_id,
                IrisMatchResult.candidate_enrollment_id == enrollment_id,
            )
        )
    )
    db.delete(enrollment)
    db.flush()
    return BiometricDeletionResult(event=event)
