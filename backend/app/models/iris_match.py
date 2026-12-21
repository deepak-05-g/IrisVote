from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class IrisMatchResult(Base):
    __tablename__ = "iris_match_results"
    __table_args__ = (
        CheckConstraint(
            "normalized_hamming_distance >= 0 AND normalized_hamming_distance <= 1",
            name="ck_iris_match_results_distance",
        ),
        CheckConstraint("threshold >= 0 AND threshold <= 0.5", name="ck_iris_match_results_threshold"),
        CheckConstraint("valid_bits > 0", name="ck_iris_match_results_valid_bits"),
        CheckConstraint("query_enrollment_id != candidate_enrollment_id", name="ck_iris_match_results_not_self"),
        UniqueConstraint(
            "query_enrollment_id",
            "candidate_enrollment_id",
            name="uq_iris_match_results_enrollment_pair",
        ),
        Index("ix_iris_match_results_query_distance", "query_enrollment_id", "normalized_hamming_distance"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    query_enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("iris_enrollments.id", ondelete="CASCADE"), nullable=False
    )
    candidate_enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("iris_enrollments.id", ondelete="CASCADE"), nullable=False
    )
    normalized_hamming_distance: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    valid_bits: Mapped[int] = mapped_column(Integer, nullable=False)
    angular_shift: Mapped[int] = mapped_column(Integer, nullable=False)
    potential_match: Mapped[bool] = mapped_column(Boolean, nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(80), nullable=False)
    template_format_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    compared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class DuplicateAlert(Base):
    __tablename__ = "duplicate_alerts"
    __table_args__ = (
        CheckConstraint(
            "eye_side IN ('left', 'right')", name="ck_duplicate_alerts_eye_side"
        ),
        CheckConstraint(
            "status IN ('PENDING_REVIEW', 'UNDER_REVIEW', 'CONFIRMED_POTENTIAL_DUPLICATE', "
            "'DISMISSED', 'ESCALATED')",
            name="ck_duplicate_alerts_status",
        ),
        CheckConstraint("score >= 0 AND score <= 1", name="ck_duplicate_alerts_score"),
        CheckConstraint("threshold >= 0 AND threshold <= 0.5", name="ck_duplicate_alerts_threshold"),
        CheckConstraint("enrollment_id != candidate_enrollment_id", name="ck_duplicate_alerts_not_self"),
        Index(
            "uq_duplicate_alerts_current_pair",
            "enrollment_id",
            "candidate_registration_id",
            unique=True,
            postgresql_where=text("superseded_at IS NULL"),
            sqlite_where=text("superseded_at IS NULL"),
        ),
        Index("ix_duplicate_alerts_status_created", "status", "created_at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("iris_enrollments.id", ondelete="CASCADE"), nullable=False
    )
    candidate_registration_id: Mapped[int] = mapped_column(
        ForeignKey("registrations.id", ondelete="CASCADE"), nullable=False
    )
    candidate_enrollment_id: Mapped[int] = mapped_column(
        ForeignKey("iris_enrollments.id", ondelete="CASCADE"), nullable=False
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    valid_bits: Mapped[int] = mapped_column(Integer, nullable=False)
    angular_shift: Mapped[int] = mapped_column(Integer, nullable=False)
    eye_side: Mapped[str] = mapped_column(String(5), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="PENDING_REVIEW")
    algorithm_version: Mapped[str] = mapped_column(String(80), nullable=False)
    template_format_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DuplicateAlertReview(Base):
    __tablename__ = "duplicate_alert_reviews"
    __table_args__ = (
        CheckConstraint(
            "new_status IN ('PENDING_REVIEW', 'UNDER_REVIEW', 'CONFIRMED_POTENTIAL_DUPLICATE', "
            "'DISMISSED', 'ESCALATED')",
            name="ck_duplicate_alert_reviews_status",
        ),
        Index("ix_duplicate_alert_reviews_alert_created", "alert_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int] = mapped_column(
        ForeignKey("duplicate_alerts.id", ondelete="CASCADE"), nullable=False
    )
    previous_status: Mapped[str] = mapped_column(String(40), nullable=False)
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    reviewer_officer_id: Mapped[str | None] = mapped_column(
        ForeignKey("officers.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
