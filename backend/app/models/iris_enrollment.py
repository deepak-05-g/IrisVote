from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class IrisEnrollment(Base):
    __tablename__ = "iris_enrollments"
    __table_args__ = (
        CheckConstraint("eye_side IN ('left', 'right')", name="ck_iris_enrollments_eye_side"),
        CheckConstraint(
            "source IN ('manual', 'research_dataset')", name="ck_iris_enrollments_source"
        ),
        CheckConstraint(
            "status IN ('PROCESSING', 'PROCESSED', 'FAILED')",
            name="ck_iris_enrollments_status",
        ),
        CheckConstraint(
            "matching_status IN ('ENROLLED', 'MATCHING', 'MATCHED_REVIEW_REQUIRED', "
            "'NO_POTENTIAL_MATCH', 'MATCHING_FAILED')",
            name="ck_iris_enrollments_matching_status",
        ),
        Index("ix_iris_enrollments_registration_id", "registration_id"),
        Index("ix_iris_enrollments_status", "status"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_id: Mapped[int] = mapped_column(
        ForeignKey("registrations.id", ondelete="CASCADE"), nullable=False
    )
    eye_side: Mapped[str] = mapped_column(String(5), nullable=False)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    dataset_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    subject_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    failed_comparison_count: Mapped[int | None] = mapped_column(Integer)
    matching_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="ENROLLED", server_default="ENROLLED"
    )
    matching_failure_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    template_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    mask_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    template_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    template_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    template_format_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    quality_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    algorithm_version: Mapped[str] = mapped_column(String(80), nullable=False)
    failure_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
