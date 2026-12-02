"""add officer accounts, authentication and account audit events

Revision ID: 20261202_0004
Revises: 20261202_0003
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa

revision = "20261202_0004"
down_revision = "20261202_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "officers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("username", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "token_version",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('ADMIN', 'REVIEWER', 'VIEWER')",
            name="ck_officers_role",
        ),
        sa.CheckConstraint(
            "length(username) BETWEEN 3 AND 120",
            name="ck_officers_username_length",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_officers_username_lower",
        "officers",
        [sa.text("lower(username)")],
        unique=True,
    )
    op.create_table(
        "officer_audit_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("actor_officer_id", sa.String(length=36), nullable=True),
        sa.Column("target_officer_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("previous_role", sa.String(length=16), nullable=True),
        sa.Column("new_role", sa.String(length=16), nullable=True),
        sa.Column("previous_is_active", sa.Boolean(), nullable=True),
        sa.Column("new_is_active", sa.Boolean(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('BOOTSTRAP_ADMIN_CREATED', 'OFFICER_CREATED', "
            "'ROLE_CHANGED', 'ACTIVATED', 'DEACTIVATED')",
            name="ck_officer_audit_events_action",
        ),
        sa.ForeignKeyConstraint(
            ["actor_officer_id"], ["officers.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["target_officer_id"], ["officers.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_officer_audit_events_created",
        "officer_audit_events",
        ["created_at"],
    )
    op.add_column(
        "duplicate_alert_reviews",
        sa.Column("reviewer_officer_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_duplicate_alert_reviews_reviewer_officer_id_officers",
        "duplicate_alert_reviews",
        "officers",
        ["reviewer_officer_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_duplicate_alert_reviews_reviewer_officer_id_officers",
        "duplicate_alert_reviews",
        type_="foreignkey",
    )
    op.drop_column("duplicate_alert_reviews", "reviewer_officer_id")
    op.drop_index("ix_officer_audit_events_created", table_name="officer_audit_events")
    op.drop_table("officer_audit_events")
    op.drop_index("uq_officers_username_lower", table_name="officers")
    op.drop_table("officers")
