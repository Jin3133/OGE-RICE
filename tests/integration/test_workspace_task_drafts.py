"""Verify that imported management-unit versions and quota choices survive the merge."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from oge_main.api.app import create_app
from oge_main.api.dependencies import get_database_session


DATABASE_URL = os.getenv("OGE_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="requires migrated PostGIS")


def test_task_draft_pins_boundary_and_quota():
    engine = create_engine(DATABASE_URL)
    geometry = {
        "type": "MultiPolygon",
        "coordinates": [[[[114.2, 30.2], [114.21, 30.2], [114.21, 30.21],
                          [114.2, 30.21], [114.2, 30.2]]]],
    }
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                with TestClient(app) as client:
                    area = client.post(
                        "/api/v1/management-units",
                        headers={"Idempotency-Key": "workspace-boundary-test"},
                        json={
                            "name": "合并验证灌区", "unit_type": "irrigation_district",
                            "valid_start": "2025-01-01", "valid_end": "2025-12-31",
                            "geometry": geometry, "source_title": "测试边界",
                            "quality_statement": "测试使用", "status": "active",
                            "changed_by": "workspace.integration",
                        },
                    )
                    assert area.status_code == 201, area.text
                    stored = area.json()
                    quotas = client.get("/api/v1/agronomy/irrigation-quotas", params={
                        "province_code": "42", "analysis_date": "2025-08-16",
                        "zone_code": "jianghan_plain", "season": "middle_rice",
                        "method": "shallow_storage", "assurance_pct": 50,
                    }).json()
                    quota, = quotas["records"]
                    payload = {
                        "name": "灌区定额选择", "analysis_year": 2025, "season": "middle_rice",
                        "growth_stage_code": "full_season", "growth_stage_name": "整季",
                        "analysis_start": "2025-08-16", "analysis_end": "2025-10-05",
                        "quota_value_m3_per_mu": 313, "quota_scope": "seasonal",
                        "quota_source": "灌溉定额库", "quota_record_id": quota["id"],
                        "quota_region_override": True,
                        "area": {
                            "method": "management_unit", "geometry": stored["geometry"],
                            "display_name": "北部样方",
                            "management_unit_id": stored["properties"]["unit_id"],
                            "management_unit_revision": stored["properties"]["revision"],
                        },
                        "created_by": "workspace.integration",
                    }
                    headers = {"Idempotency-Key": "workspace-draft-test"}
                    url = "/api/v1/analysis-task-drafts"
                    created = client.post(url, json=payload, headers=headers)
                    assert created.status_code == 201, created.text
                    record = created.json()
                    assert record["area"]["management_unit_revision"] == 1
                    assert record["area"]["geometry"] == stored["geometry"]
                    assert record["area"]["display_name"] == "北部样方"
                    assert record["quota_region_override"]
                    assert record["quota_record_id"] == quota["id"]
                    assert record["quota_value_m3_per_mu"] == 313
                    assert client.post(url, json=payload, headers=headers).json() == record
                    payload["quota_value_m3_per_mu"] = 325
                    rejected = client.post(
                        url, json=payload, headers={"Idempotency-Key": "workspace-mismatch-test"},
                    )
                    assert rejected.status_code == 422 and rejected.json()["error"]["code"] == "QUOTA_MISMATCH"
            transaction.rollback()
    finally:
        engine.dispose()


def test_published_haimen_boundary_round_trips_on_save_and_revision():
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                with TestClient(app) as client:
                    features = client.get("/api/v1/reference-areas").json()["features"]
                    haimen = next(
                        feature for feature in features
                        if feature["properties"]["area_id"] == "admin.320614"
                    )
                    jiangxia = next(
                        feature for feature in features
                        if feature["properties"]["area_id"] == "admin.420115"
                    )
                    record = {
                        "name": "海门区用水分析",
                        "analysis_year": 2025,
                        "season": "single_season_rice",
                        "growth_stage_code": "full_season",
                        "growth_stage_name": "整季",
                        "analysis_start": "2025-08-16",
                        "analysis_end": "2025-10-05",
                        "quota_value_m3_per_mu": 460,
                        "quota_source": "江苏灌溉定额库",
                        "quota_scope": "seasonal",
                        "quota_record_id": "jiangsu-sushuijie-2025-2.tongnan_yangtze_plain.rice.general.p50",
                        "area": {
                            "method": "reference_area",
                            "source_area_id": haimen["properties"]["area_id"],
                            "display_name": haimen["properties"]["name"],
                            "geometry": haimen["geometry"],
                        },
                        "created_by": "workspace.integration",
                    }
                    url = "/api/v1/analysis-task-drafts"
                    created = client.post(url, json=record, headers={"Idempotency-Key": "haimen-create-test"})
                    assert created.status_code == 201, created.text
                    saved = created.json()
                    assert saved["area"]["geometry"] == haimen["geometry"]
                    assert saved["quota_record_id"] == record["quota_record_id"]
                    revised = client.post(
                        f"{url}/{saved['draft_id']}/versions",
                        json={
                            **record, "expected_revision": 1, "change_reason": "试验更新任务版本",
                        },
                        headers={"Idempotency-Key": "haimen-revise-test"},
                    )
                    assert revised.status_code == 201, revised.text
                    assert revised.json()["revision"] == 2
                    assert revised.json()["area"]["geometry"] == haimen["geometry"]

                    record["area"]["geometry"] = jiangxia["geometry"]
                    mismatch = client.post(url, json=record, headers={"Idempotency-Key": "haimen-wrong-area"})
                    assert mismatch.status_code == 422
                    assert mismatch.json()["error"]["code"] == "REFERENCE_AREA_GEOMETRY_MISMATCH"
            transaction.rollback()
    finally:
        engine.dispose()
