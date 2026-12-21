"""Persist the packed iris template format version."""

import sqlalchemy as sa
from alembic import op

revision = "20261206_0007"
down_revision = "20261206_0006"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("iris_enrollments", "iris_match_results", "duplicate_alerts"):
        op.add_column(
            table,
            sa.Column(
                "template_format_version",
                sa.Integer(),
                server_default=sa.text("1"),
                nullable=False,
            ),
        )


def downgrade():
    for table in ("duplicate_alerts", "iris_match_results", "iris_enrollments"):
        op.drop_column(table, "template_format_version")
