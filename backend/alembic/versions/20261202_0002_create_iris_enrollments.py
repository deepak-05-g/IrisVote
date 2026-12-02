"""create iris enrollments

Revision ID: 20261202_0002
Revises: 20261107_0001
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa

revision = "20261202_0002"
down_revision = "20261107_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "iris_enrollments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("registration_id", sa.Integer(), nullable=False),
        sa.Column("eye_side", sa.String(length=5), nullable=False),
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("dataset_name", sa.String(length=120), nullable=True),
        sa.Column("subject_reference", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("template_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("mask_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("template_width", sa.Integer(), nullable=True),
        sa.Column("template_height", sa.Integer(), nullable=True),
        sa.Column("quality_json", sa.Text(), nullable=True),
        sa.Column("algorithm_version", sa.String(length=80), nullable=False),
        sa.Column("failure_code", sa.String(length=40), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("eye_side IN ('left', 'right')", name="ck_iris_enrollments_eye_side"),
        sa.CheckConstraint(
            "source IN ('manual', 'research_dataset')", name="ck_iris_enrollments_source"
        ),
        sa.CheckConstraint(
            "status IN ('PROCESSING', 'PROCESSED', 'FAILED')",
            name="ck_iris_enrollments_status",
        ),
        sa.ForeignKeyConstraint(
            ["registration_id"], ["registrations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_iris_enrollments_registration_id", "iris_enrollments", ["registration_id"]
    )
    op.create_index("ix_iris_enrollments_status", "iris_enrollments", ["status"])


def downgrade() -> None:
    op.drop_index("ix_iris_enrollments_status", table_name="iris_enrollments")
    op.drop_index("ix_iris_enrollments_registration_id", table_name="iris_enrollments")
    op.drop_table("iris_enrollments")
