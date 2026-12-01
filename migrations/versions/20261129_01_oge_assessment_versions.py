"""Persist immutable OGE-backed assessment revisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261129_01"
down_revision = "20261120_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "oge_assessment_versions",
        sa.Column("assessment_id", sa.String(100), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("snapshot", JSONB(), nullable=False),
        sa.CheckConstraint("revision >= 1", name=op.f("ck_oge_assessment_versions_revision_positive")),
    )


def downgrade() -> None:
    op.drop_table("oge_assessment_versions")
