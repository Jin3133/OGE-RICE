"""Store catalog choices and register the OGE Jiangxia study area."""
import sqlalchemy as sa
from alembic import op

revision = "20261201_01"
down_revision = "20261129_01"
branch_labels = None
depends_on = None

TABLE = "analysis_task_draft_versions"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("quota_scope", sa.String(20), nullable=False, server_default="stage"))
    op.add_column(TABLE, sa.Column("quota_record_id", sa.String(200), nullable=True))
    op.drop_constraint(op.f("ck_analysis_task_draft_versions_season_allowed"), TABLE, type_="check")
    op.create_check_constraint(op.f("ck_analysis_task_draft_versions_season_allowed"), TABLE,
                               "season IN ('single_season_rice', 'early_rice', 'middle_rice', 'late_rice')")
    op.create_check_constraint(op.f("ck_analysis_task_draft_versions_quota_scope_allowed"), TABLE,
                               "quota_scope IN ('seasonal','stage')")
    op.execute("""
        INSERT INTO spatial_assets (asset_id, href, media_type, roles, crs, created_at, source)
        VALUES ('oge.jiangxia.1km', '/api/v1/reference-areas', 'application/geo+json',
                ARRAY['boundary'], 'EPSG:4326', CURRENT_TIMESTAMP,
                jsonb_build_object('title', 'OGE 江夏实测任务分析范围'))
        ON CONFLICT DO NOTHING
    """)
    op.execute("""
        INSERT INTO reference_area_versions (area_id, revision, name, area_type, administrative_code,
             boundary_asset_id, geom, quality, status, change_reason, changed_by, changed_at)
        VALUES ('oge.jiangxia.1km', 1, '江夏 1 公里样区', 'technical_study_area', '420115',
             'oge.jiangxia.1km',
             ST_Multi(ST_SnapToGrid(ST_Transform(ST_MakeEnvelope(230000,3345000,231000,3346000,32650),4326),0.000000001)),
             jsonb_build_object('status','verified','statement','范围与江夏 OGE V6 任务一致。',
               'quota_zone_code','jianghan_plain','quota_zone_name','江汉平原区（Ⅶ区）','oge_unit_id','JX1K_R07C05_SW'),
             'active', '登记已有 OGE 样区', 'deployment', CURRENT_TIMESTAMP)
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DELETE FROM reference_area_versions WHERE area_id = 'oge.jiangxia.1km' AND revision = 1")
    op.execute("DELETE FROM spatial_assets WHERE asset_id = 'oge.jiangxia.1km'")
    op.drop_constraint(op.f("ck_analysis_task_draft_versions_quota_scope_allowed"), TABLE, type_="check")
    op.drop_constraint(op.f("ck_analysis_task_draft_versions_season_allowed"), TABLE, type_="check")
    op.create_check_constraint(op.f("ck_analysis_task_draft_versions_season_allowed"), TABLE,
                               "season IN ('single_season_rice', 'early_rice', 'late_rice')")
    op.drop_column(TABLE, "quota_record_id")
    op.drop_column(TABLE, "quota_scope")
