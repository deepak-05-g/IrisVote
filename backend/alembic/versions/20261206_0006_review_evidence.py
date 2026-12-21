"""Version review decisions and preserve superseded alert evidence."""

import sqlalchemy as sa
from alembic import op

revision = "20261206_0006"
down_revision = "20261202_0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("iris_enrollments", sa.Column("failed_comparison_count", sa.Integer()))
    op.add_column("duplicate_alerts", sa.Column("revision", sa.Integer(), server_default="1", nullable=False))
    op.add_column("duplicate_alerts", sa.Column("superseded_at", sa.DateTime(timezone=True)))
    op.create_index(
        "uq_duplicate_alerts_current_pair", "duplicate_alerts",
        ["enrollment_id", "candidate_registration_id"], unique=True,
        postgresql_where=sa.text("superseded_at IS NULL"),
    )
    op.drop_constraint("uq_duplicate_alerts_query_candidate", "duplicate_alerts", type_="unique")
    op.execute("UPDATE iris_enrollments SET matching_status = 'ENROLLED' WHERE matching_status = 'MATCHING'")


def downgrade():
    # Restoring the old constraint is safe only when no pair has multiple versions.
    op.create_unique_constraint(
        "uq_duplicate_alerts_query_candidate", "duplicate_alerts",
        ["enrollment_id", "candidate_registration_id"],
    )
    op.drop_index("uq_duplicate_alerts_current_pair", table_name="duplicate_alerts")
    op.drop_column("duplicate_alerts", "superseded_at")
    op.drop_column("duplicate_alerts", "revision")
    op.drop_column("iris_enrollments", "failed_comparison_count")
