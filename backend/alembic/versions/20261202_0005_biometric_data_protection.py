"""add biometric deletion audit and review-history archives

Revision ID: 20261202_0005
Revises: 20261202_0004
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa

revision = "20261202_0005"
down_revision = "20261202_0004"
branch_labels = None
depends_on = None


ALERT_STATUSES = (
    "'PENDING_REVIEW', 'UNDER_REVIEW', 'CONFIRMED_POTENTIAL_DUPLICATE', "
    "'DISMISSED', 'ESCALATED'"
)


def upgrade() -> None:
    op.create_table(
        "biometric_deletion_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "action",
            sa.String(length=48),
            server_default="ENROLLMENT_BIOMETRIC_DATA_DELETED",
            nullable=False,
        ),
        sa.Column("enrollment_reference", sa.Integer(), nullable=False),
        sa.Column("registration_reference", sa.Integer(), nullable=False),
        sa.Column("officer_id", sa.String(length=36), nullable=False),
        sa.Column("officer_name", sa.String(length=120), nullable=False),
        sa.Column("affected_alert_count", sa.Integer(), nullable=False),
        sa.Column("preserved_review_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action = 'ENROLLMENT_BIOMETRIC_DATA_DELETED'",
            name="ck_biometric_deletion_events_action",
        ),
        sa.CheckConstraint(
            "affected_alert_count >= 0",
            name="ck_biometric_deletion_events_alert_count",
        ),
        sa.CheckConstraint(
            "preserved_review_count >= 0",
            name="ck_biometric_deletion_events_review_count",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_biometric_deletion_events_created",
        "biometric_deletion_events",
        ["created_at"],
    )
    op.create_index(
        "ix_biometric_deletion_events_enrollment",
        "biometric_deletion_events",
        ["enrollment_reference"],
    )
    op.create_table(
        "biometric_deletion_alert_archive",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("deletion_event_id", sa.Integer(), nullable=False),
        sa.Column("alert_reference", sa.Integer(), nullable=False),
        sa.Column("candidate_registration_reference", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("alert_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["deletion_event_id"],
            ["biometric_deletion_events.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "deletion_event_id",
            "alert_reference",
            name="uq_biometric_deletion_alert_archive_event_alert",
        ),
    )
    op.create_index(
        "ix_biometric_deletion_alert_archive_event",
        "biometric_deletion_alert_archive",
        ["deletion_event_id"],
    )
    op.create_table(
        "biometric_deletion_review_archive",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("deletion_event_id", sa.Integer(), nullable=False),
        sa.Column("alert_reference", sa.Integer(), nullable=False),
        sa.Column("review_reference", sa.Integer(), nullable=False),
        sa.Column("previous_status", sa.String(length=40), nullable=False),
        sa.Column("new_status", sa.String(length=40), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            f"new_status IN ({ALERT_STATUSES})",
            name="ck_biometric_deletion_review_archive_status",
        ),
        sa.ForeignKeyConstraint(
            ["deletion_event_id"],
            ["biometric_deletion_events.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "deletion_event_id",
            "review_reference",
            name="uq_biometric_deletion_review_archive_event_review",
        ),
    )
    op.create_index(
        "ix_biometric_deletion_review_archive_event",
        "biometric_deletion_review_archive",
        ["deletion_event_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_biometric_deletion_review_archive_event",
        table_name="biometric_deletion_review_archive",
    )
    op.drop_table("biometric_deletion_review_archive")
    op.drop_index(
        "ix_biometric_deletion_alert_archive_event",
        table_name="biometric_deletion_alert_archive",
    )
    op.drop_table("biometric_deletion_alert_archive")
    op.drop_index(
        "ix_biometric_deletion_events_enrollment",
        table_name="biometric_deletion_events",
    )
    op.drop_index(
        "ix_biometric_deletion_events_created",
        table_name="biometric_deletion_events",
    )
    op.drop_table("biometric_deletion_events")
