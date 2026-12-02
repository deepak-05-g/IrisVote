"""add iris matching results and duplicate alert review

Revision ID: 20261202_0003
Revises: 20261202_0002
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa

revision = "20261202_0003"
down_revision = "20261202_0002"
branch_labels = None
depends_on = None

ALERT_STATUSES = (
    "'PENDING_REVIEW', 'UNDER_REVIEW', 'CONFIRMED_POTENTIAL_DUPLICATE', "
    "'DISMISSED', 'ESCALATED'"
)


def upgrade() -> None:
    with op.batch_alter_table("iris_enrollments") as batch_op:
        batch_op.add_column(
            sa.Column(
                "matching_status",
                sa.String(length=32),
                server_default="ENROLLED",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("matching_failure_code", sa.String(length=40), nullable=True)
        )
        batch_op.create_check_constraint(
            "ck_iris_enrollments_matching_status",
            "matching_status IN ('ENROLLED', 'MATCHING', 'MATCHED_REVIEW_REQUIRED', "
            "'NO_POTENTIAL_MATCH', 'MATCHING_FAILED')",
        )
    op.create_table(
        "iris_match_results",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("query_enrollment_id", sa.Integer(), nullable=False),
        sa.Column("candidate_enrollment_id", sa.Integer(), nullable=False),
        sa.Column("normalized_hamming_distance", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("valid_bits", sa.Integer(), nullable=False),
        sa.Column("angular_shift", sa.Integer(), nullable=False),
        sa.Column("potential_match", sa.Boolean(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=80), nullable=False),
        sa.Column(
            "compared_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "normalized_hamming_distance >= 0 AND normalized_hamming_distance <= 1",
            name="ck_iris_match_results_distance",
        ),
        sa.CheckConstraint("threshold >= 0 AND threshold <= 0.5", name="ck_iris_match_results_threshold"),
        sa.CheckConstraint("valid_bits > 0", name="ck_iris_match_results_valid_bits"),
        sa.CheckConstraint(
            "query_enrollment_id != candidate_enrollment_id",
            name="ck_iris_match_results_not_self",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_enrollment_id"], ["iris_enrollments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["query_enrollment_id"], ["iris_enrollments.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "query_enrollment_id",
            "candidate_enrollment_id",
            name="uq_iris_match_results_enrollment_pair",
        ),
    )
    op.create_index(
        "ix_iris_match_results_query_distance",
        "iris_match_results",
        ["query_enrollment_id", "normalized_hamming_distance"],
    )
    op.create_table(
        "duplicate_alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("enrollment_id", sa.Integer(), nullable=False),
        sa.Column("candidate_registration_id", sa.Integer(), nullable=False),
        sa.Column("candidate_enrollment_id", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("valid_bits", sa.Integer(), nullable=False),
        sa.Column("angular_shift", sa.Integer(), nullable=False),
        sa.Column("eye_side", sa.String(length=5), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("algorithm_version", sa.String(length=80), nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("eye_side IN ('left', 'right')", name="ck_duplicate_alerts_eye_side"),
        sa.CheckConstraint(
            f"status IN ({ALERT_STATUSES})", name="ck_duplicate_alerts_status"
        ),
        sa.CheckConstraint("score >= 0 AND score <= 1", name="ck_duplicate_alerts_score"),
        sa.CheckConstraint("threshold >= 0 AND threshold <= 0.5", name="ck_duplicate_alerts_threshold"),
        sa.CheckConstraint(
            "enrollment_id != candidate_enrollment_id",
            name="ck_duplicate_alerts_not_self",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_enrollment_id"], ["iris_enrollments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["candidate_registration_id"], ["registrations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["enrollment_id"], ["iris_enrollments.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "enrollment_id",
            "candidate_registration_id",
            name="uq_duplicate_alerts_query_candidate",
        ),
    )
    op.create_index(
        "ix_duplicate_alerts_status_created",
        "duplicate_alerts",
        ["status", "created_at"],
    )
    op.create_table(
        "duplicate_alert_reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("alert_id", sa.Integer(), nullable=False),
        sa.Column("previous_status", sa.String(length=40), nullable=False),
        sa.Column("new_status", sa.String(length=40), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("reviewer_id", sa.String(length=120), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"new_status IN ({ALERT_STATUSES})",
            name="ck_duplicate_alert_reviews_status",
        ),
        sa.ForeignKeyConstraint(["alert_id"], ["duplicate_alerts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_duplicate_alert_reviews_alert_created",
        "duplicate_alert_reviews",
        ["alert_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_duplicate_alert_reviews_alert_created", table_name="duplicate_alert_reviews")
    op.drop_table("duplicate_alert_reviews")
    op.drop_index("ix_duplicate_alerts_status_created", table_name="duplicate_alerts")
    op.drop_table("duplicate_alerts")
    op.drop_index("ix_iris_match_results_query_distance", table_name="iris_match_results")
    op.drop_table("iris_match_results")
    with op.batch_alter_table("iris_enrollments") as batch_op:
        batch_op.drop_constraint("ck_iris_enrollments_matching_status", type_="check")
        batch_op.drop_column("matching_failure_code")
        batch_op.drop_column("matching_status")
