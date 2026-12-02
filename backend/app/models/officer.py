from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Officer(Base):
    __tablename__ = "officers"
    __table_args__ = (
        CheckConstraint(
            "role IN ('ADMIN', 'REVIEWER', 'VIEWER')",
            name="ck_officers_role",
        ),
        CheckConstraint(
            "length(username) BETWEEN 3 AND 120",
            name="ck_officers_username_length",
        ),
        Index("uq_officers_username_lower", text("lower(username)"), unique=True),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    username: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="VIEWER")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class OfficerAuditEvent(Base):
    __tablename__ = "officer_audit_events"
    __table_args__ = (
        CheckConstraint(
            "action IN ('BOOTSTRAP_ADMIN_CREATED', 'OFFICER_CREATED', "
            "'ROLE_CHANGED', 'ACTIVATED', 'DEACTIVATED')",
            name="ck_officer_audit_events_action",
        ),
        Index("ix_officer_audit_events_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_officer_id: Mapped[str | None] = mapped_column(
        ForeignKey("officers.id", ondelete="SET NULL"), nullable=True
    )
    target_officer_id: Mapped[str] = mapped_column(
        ForeignKey("officers.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    new_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    previous_is_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    new_is_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
