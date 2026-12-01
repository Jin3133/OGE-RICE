"""Save scope labels and explicit regional quota selections with task versions."""

import sqlalchemy as sa
from alembic import op

revision = "20261202_03"
down_revision = "20261202_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analysis_task_draft_versions", sa.Column("area_display_name", sa.String(120)))
    op.add_column(
        "analysis_task_draft_versions",
        sa.Column("quota_region_override", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("analysis_task_draft_versions", "quota_region_override")
    op.drop_column("analysis_task_draft_versions", "area_display_name")
