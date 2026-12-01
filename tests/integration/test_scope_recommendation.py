"""Verify region and crop-calendar recommendations from geometry, not draft labels."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from oge_main.api.app import create_app
from oge_main.api.dependencies import get_database_session


URL = os.getenv("OGE_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="requires migrated PostGIS")


@pytest.fixture
def client():
    engine = create_engine(URL)
    try:
        with Session(engine) as session:
            app = create_app()
            app.dependency_overrides[get_database_session] = lambda: session
            with TestClient(app) as api:
                yield api
    finally:
        engine.dispose()


def polygon(west, south, east, north):
    return {"type": "Polygon", "coordinates": [
        [[west, south], [east, south], [east, north], [west, north], [west, south]],
    ]}


def test_existing_sample_and_district_can_be_resolved(client):
    areas = client.get("/api/v1/reference-areas").json()["features"]
    area_map = {f["properties"]["area_id"]: f for f in areas}
    assert area_map["admin.420115"]["properties"]["name"] == "武汉市江夏区"
    assert area_map["admin.320614"]["properties"]["name"] == "南通市海门区"
    geometry = area_map["oge.jiangxia.1km"]["geometry"]
    outcome = client.post("/api/v1/agronomy/scope-recommendation", json={
        "geometry": geometry, "start_date": "2025-08-10", "end_date": "2025-08-18",
        "season": "middle_rice",
    })
    assert outcome.status_code == 200, outcome.text
    result = outcome.json()
    assert result["province_code"] == "42"
    assert result["administrative_code"] == "420115"
    assert result["zone_code"] == "jianghan_plain"
    assert result["recommended_stage"]["code"] == "heading_flowering"
    assert result["recommended_stage"]["start"] == "2025-08-03"
    assert result["recommended_stage"]["end"] == "2025-08-23"


def test_date_range_uses_both_endpoints(client):
    geometry = polygon(114.198, 30.207, 114.201, 30.211)
    case = {"geometry": geometry, "start_date": "2025-08-10", "season": "middle_rice"}
    mixed = client.post("/api/v1/agronomy/scope-recommendation", json={
        **case, "end_date": "2025-09-01",
    }).json()
    assert mixed["administrative_code"] == "420115"
    assert mixed["recommended_stage"] is None
    assert [stage["code"] for stage in mixed["matching_stages"]] == ["heading_flowering"]
    invalid = client.post("/api/v1/agronomy/scope-recommendation", json={
        **case, "end_date": "2025-08-08",
    })
    assert invalid.status_code == 422


def test_haimen_dates_and_province_only_fallback(client):
    areas = client.get("/api/v1/reference-areas").json()["features"]
    haimen = next(f["geometry"] for f in areas if f["properties"]["area_id"] == "admin.320614")
    recommendation = client.post("/api/v1/agronomy/scope-recommendation", json={
        "geometry": haimen, "start_date": "2025-08-16", "end_date": "2025-08-18",
        "season": "single_season_rice",
    }).json()
    assert recommendation["zone_code"] == "tongnan_yangtze_plain"
    assert recommendation["recommended_stage"]["code"] == "jointing_booting"

    outcome = client.post("/api/v1/agronomy/scope-recommendation", json={
        "geometry": polygon(114.25, 30.57, 114.26, 30.58),
    }).json()
    assert outcome["province_code"] == "42"
    assert outcome["zone_code"] is None
    assert outcome["recommended_stage"] is None


def test_invalid_or_ambiguous_geometry_has_no_invented_region(client):
    incorrect = client.post("/api/v1/agronomy/scope-recommendation", json={
        "geometry": polygon(193, 30, 194, 31),
    })
    assert incorrect.status_code == 422
    crosses_provinces = client.post("/api/v1/agronomy/scope-recommendation", json={
        "geometry": polygon(114.2, 28.1, 114.3, 30.3),
    }).json()
    assert crosses_provinces["province_code"] is None and crosses_provinces["zone_code"] is None
