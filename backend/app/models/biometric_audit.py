from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class BiometricDeletionEvent(Base):
    __tablename__ = "biometric_deletion_events"
    __table_args__ = (
        CheckConstraint(
            "action = 'ENROLLMENT_BIOMETRIC_DATA_DELETED'",
            name="ck_biometric_deletion_events_action",
        ),
        CheckConstraint("affected_alert_count >= 0", name="ck_biometric_deletion_events_alert_count"),
        CheckConstraint(
            "preserved_review_count >= 0",
            name="ck_biometric_deletion_events_review_count",
        ),
        Index("ix_biometric_deletion_events_created", "created_at"),
        Index("ix_biometric_deletion_events_enrollment", "enrollment_reference"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(
        String(48),
        nullable=False,
        default="ENROLLMENT_BIOMETRIC_DATA_DELETED",
        server_default="ENROLLMENT_BIOMETRIC_DATA_DELETED",
    )
    enrollment_reference: Mapped[int] = mapped_column(Integer, nullable=False)
    registration_reference: Mapped[int] = mapped_column(Integer, nullable=False)
    officer_id: Mapped[str] = mapped_column(String(36), nullable=False)
    officer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    affected_alert_count: Mapped[int] = mapped_column(Integer, nullable=False)
    preserved_review_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiometricDeletionAlertArchive(Base):
    __tablename__ = "biometric_deletion_alert_archive"
    __table_args__ = (
        Index("ix_biometric_deletion_alert_archive_event", "deletion_event_id"),
        UniqueConstraint(
            "deletion_event_id",
            "alert_reference",
            name="uq_biometric_deletion_alert_archive_event_alert",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deletion_event_id: Mapped[int] = mapped_column(
        ForeignKey("biometric_deletion_events.id", ondelete="CASCADE"), nullable=False
    )
    alert_reference: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_registration_reference: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    alert_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BiometricDeletionReviewArchive(Base):
    __tablename__ = "biometric_deletion_review_archive"
    __table_args__ = (
        CheckConstraint(
            "new_status IN ('PENDING_REVIEW', 'UNDER_REVIEW', "
            "'CONFIRMED_POTENTIAL_DUPLICATE', 'DISMISSED', 'ESCALATED')",
            name="ck_biometric_deletion_review_archive_status",
        ),
        Index("ix_biometric_deletion_review_archive_event", "deletion_event_id"),
        UniqueConstraint(
            "deletion_event_id",
            "review_reference",
            name="uq_biometric_deletion_review_archive_event_review",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deletion_event_id: Mapped[int] = mapped_column(
        ForeignKey("biometric_deletion_events.id", ondelete="CASCADE"), nullable=False
    )
    alert_reference: Mapped[int] = mapped_column(Integer, nullable=False)
    review_reference: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_status: Mapped[str] = mapped_column(String(40), nullable=False)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
