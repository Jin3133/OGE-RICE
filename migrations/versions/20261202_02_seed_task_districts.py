"""Register versioned, source-backed task scope options for Jiangxia and Haimen."""

import json
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "20261202_02"
down_revision = "20261202_01"
branch_labels = None
depends_on = None

DATA = Path(__file__).resolve().parents[2] / "data" / "reference" / "agronomy" / "scope-districts-v1.json"
AREA_IDS = ("admin.320614", "admin.420115")


def upgrade() -> None:
    snapshot = json.loads(DATA.read_text(encoding="utf-8"))
    source = snapshot["source"]
    for feature in snapshot["features"]:
        properties = feature["properties"]
        area_id = f'admin.{properties["code"]}'
        params = {
            "area_id": area_id,
            "code": properties["code"],
            "name": properties["name"],
            "geometry": json.dumps(feature["geometry"]),
            "source": json.dumps({
                "title": "geoBoundaries · © OpenStreetMap contributors",
                "url": source["simplifiedGeometryGeoJSON"],
                "license": source["boundaryLicense"],
                "license_url": source["licenseSource"],
                "data_year": source["boundaryYearRepresented"],
                "source_id": feature["id"],
            }, ensure_ascii=False),
            "quality": json.dumps({
                "status": "illustrative",
                "statement": "2017 年简化行政范围，用于定位及选择分析区。",
                "quota_zone_code": properties["quota_zone_code"],
                "quota_zone_name": properties["quota_zone_name"],
            }, ensure_ascii=False),
        }
        connection = op.get_bind()
        connection.execute(sa.text("""
            INSERT INTO spatial_assets (asset_id, href, media_type, roles, crs, created_at, source)
            VALUES (:area_id, '/api/v1/reference-areas', 'application/geo+json',
                    ARRAY['boundary'], 'EPSG:4326', CURRENT_TIMESTAMP, CAST(:source AS jsonb))
            ON CONFLICT DO NOTHING
        """), params)
        connection.execute(sa.text("""
            INSERT INTO reference_area_versions (
                area_id, revision, name, area_type, administrative_code,
                boundary_asset_id, geom, quality, status, change_reason, changed_by, changed_at
            )
            VALUES (:area_id, 1, :name, 'administrative_district', :code,
                    :area_id, ST_Multi(ST_CollectionExtract(ST_MakeValid(
                        ST_SetSRID(ST_GeomFromGeoJSON(:geometry), 4326)), 3)),
                    CAST(:quality AS jsonb), 'active', '登记可选行政参考范围', 'deployment',
                    CURRENT_TIMESTAMP)
            ON CONFLICT DO NOTHING
        """), params)


def downgrade() -> None:
    connection = op.get_bind()
    for area_id in AREA_IDS:
        connection.execute(sa.text("""
            DELETE FROM reference_area_versions WHERE area_id = :area_id AND revision = 1
        """), {"area_id": area_id})
        connection.execute(sa.text("""
            DELETE FROM spatial_assets WHERE asset_id = :area_id
        """), {"area_id": area_id})
