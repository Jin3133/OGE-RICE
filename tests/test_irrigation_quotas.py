from datetime import date

from fastapi.testclient import TestClient

from oge_main.api.app import create_app
from oge_main.application.irrigation_quotas import lookup_quotas

BASE = "/api/v1/agronomy/irrigation-quotas"


def test_jiangxia_old_standard_has_different_rice_seasons():
    terms = lookup_quotas(
        province_code="42", analysis_date=date(2025, 8, 16), zone_code="jianghan_plain",
        method="flooding", assurance_pct=50,
    )
    assert {r.season: r.value_m3_per_mu for r in terms.records} == {
        "early_rice": 221, "middle_rice": 325, "late_rice": 276,
    }


def test_new_standard_does_not_return_expired_hubei_quotas():
    terms = lookup_quotas(province_code="42", analysis_date=date(2026, 4, 13))
    assert not terms.records
    assert [s.reference for s in terms.standards] == ["DB42/T 1528—2026"]
    assert terms.standards[0].status == "pending_extraction"


def test_api_conversion_and_strict_stage_filter():
    with TestClient(create_app()) as client:
        params = {
            "province_code": "32", "analysis_date": "2025-08-20", "zone_code": "tongnan_yangtze_plain",
            "method": "general", "assurance_pct": 50,
        }
        response = client.get(BASE, params=params)
        assert response.status_code == 200
        record, = response.json()["records"]
        assert record["original_unit"] == "m3/hm2"
        assert record["value_m3_per_mu"] == 460
        assert record["standard"]["reference"] == "苏水节〔2025〕2号"
        stage = client.get(BASE, params={**params, "scope": "stage", "stage_code": "heading_flowering"})
        assert stage.status_code == 200 and stage.json()["records"] == []
        assert client.get(BASE, params={**params, "scope": "stage"}).status_code == 422
        assert client.get(BASE, params={**params, "season": "early_rice"}).json()["records"] == []
