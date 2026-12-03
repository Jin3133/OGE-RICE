"""Register the fixed Yuelai analysis boundary without importing any area result."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func

from oge_main.infrastructure.database.models import ReferenceAreaVersionRow, ResourceHeadRow, SpatialAssetRow
from oge_main.infrastructure.database.session import DatabaseSettings, create_session_factory

ROOT = Path(__file__).resolve().parents[1]
AREA_ID = "oge.yuelai.analysis.v1"
ASSET_ID = "asset.yuelai.analysis-boundary.affine-6gcp-v1"


def main() -> None:
    registry = json.loads((ROOT / "data/catalog/yuelai_boundary_registry.json").read_text())
    asset = next(item for item in registry["assets"] if item["role"] == "analysis_boundary_wgs84")
    data = (ROOT / asset["path"]).read_bytes()
    checksum = hashlib.sha256(data).hexdigest()
    if checksum != asset["sha256"]:
        raise ValueError("Yuelai boundary checksum does not match the fixed registry")
    geometry = json.loads(data)["features"][0]["geometry"]
    now = datetime.now(UTC)
    factory = create_session_factory(DatabaseSettings.from_environment())
    with factory.begin() as session:
        if session.get(ReferenceAreaVersionRow, (AREA_ID, 1)):
            stored = session.get(SpatialAssetRow, ASSET_ID)
            if stored is None or stored.checksum_sha256 != checksum:
                raise ValueError("Stored Yuelai boundary differs from the registered version")
            print(f"already registered: {AREA_ID}@1")
            return
        session.add(SpatialAssetRow(
            asset_id=ASSET_ID, href=asset["path"], media_type="application/geo+json",
            roles=["boundary", "overview"], crs="EPSG:4326", checksum_sha256=checksum,
            created_at=now,
            source={"title": "悦来灌区影像配准分析边界", "version": registry["boundary_version"]},
        ))
        session.flush()
        session.add(ReferenceAreaVersionRow(
            area_id=AREA_ID, revision=1, name="悦来灌区", area_type="technical_study_area",
            administrative_code="320614", boundary_asset_id=ASSET_ID,
            geom=func.ST_SetSRID(func.ST_GeomFromGeoJSON(json.dumps(geometry)), 4326),
            quality={"status": "unverified", "statement": "沿用已保存的悦来影像配准分析边界。",
                     "quota_zone_code": "tongnan_yangtze_plain", "quota_zone_name": "通南沿江平原区",
                     "oge_unit_id": "HGZ_YUELAI"},
            status="active", changed_at=now, changed_by="team.seed",
            change_reason="登记悦来 OGE 分析范围，复用固定边界版本",
        ))
        session.add(ResourceHeadRow(
            resource_type="reference_area", resource_id=AREA_ID, current_revision=1, updated_at=now,
        ))
    print(f"registered: {AREA_ID}@1")


if __name__ == "__main__":
    main()
