"""Link task draft selections to versioned management-unit boundaries."""

import sqlalchemy as sa
from alembic import op

revision = "20261201_01"
down_revision = "20261120_02"
branch_labels = None
depends_on = None

table = "analysis_task_draft_versions"
area_method = "ck_analysis_task_draft_versions_area_method_allowed"
unit_consistency = "ck_analysis_task_draft_versions_management_unit_consistent"
unit_foreign_key = "fk_task_draft_management_unit_revision"


def upgrade() -> None:
    op.add_column(table, sa.Column("management_unit_id", sa.String(100)))
    op.add_column(table, sa.Column("management_unit_revision", sa.Integer()))
    op.drop_constraint(op.f(area_method), table, type_="check")
    op.create_check_constraint(
        op.f(area_method), table,
        "area_method IN ('reference_area', 'management_unit', 'rectangle', 'polygon')",
    )
    op.create_check_constraint(
        op.f(unit_consistency), table,
        "(area_method = 'management_unit' AND management_unit_id IS NOT NULL AND management_unit_revision IS NOT NULL) OR "
        "(area_method <> 'management_unit' AND management_unit_id IS NULL AND management_unit_revision IS NULL)",
    )
    op.create_foreign_key(
        unit_foreign_key, table, "management_unit_versions",
        ["management_unit_id", "management_unit_revision"], ["unit_id", "revision"],
    )


def downgrade() -> None:
    op.drop_constraint(unit_foreign_key, table, type_="foreignkey")
    op.drop_constraint(op.f(unit_consistency), table, type_="check")
    op.drop_constraint(op.f(area_method), table, type_="check")
    op.execute("UPDATE analysis_task_draft_versions SET area_method = 'polygon' WHERE area_method = 'management_unit'")
    op.create_check_constraint(
        op.f(area_method), table, "area_method IN ('reference_area', 'rectangle', 'polygon')",
    )
    op.drop_column(table, "management_unit_revision")
    op.drop_column(table, "management_unit_id")
