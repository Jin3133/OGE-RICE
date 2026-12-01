from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from oge_main.api import create_app
from tools.run_seasonal_scenario import SCENARIO_ID, build_result

ROOT = Path(__file__).resolve().parents[1]


def evidence() -> dict:
    return {
        "review_id": "YUELAI-REVIEW-01",
        "status": "verification_pending",
        "official_irrigation_unit": False,
        "confirmed_rice_area_m2": None,
        "season_year": None,
        "annotated_area_m2_draft": 112749.07,
        "window_area_m2_draft": 250252.53,
        "center_lon_lat_wgs84": [121.4271216, 32.0239209],
        "mask_sha256": "test-fixture",
    }


def parameters() -> bytes:
    return (ROOT / "data/reference/agronomy/haimen-rice-v1.json").read_bytes()


def test_api_serves_seasonal_scenario_without_promoting_it_to_stage_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = build_result(json.dumps(evidence()).encode(), parameters())
    directory = tmp_path / "scenario-v1"
    directory.mkdir()
    (directory / "demand-result.json").write_text(
        json.dumps(result, ensure_ascii=False), encoding="utf-8",
    )
    monkeypatch.setenv("OGE_BUSINESS_RESULTS_DIR", str(tmp_path))
    response = TestClient(create_app()).get(f"/api/v1/business-results/{SCENARIO_ID}")
    assert response.status_code == 200
    payload = response.json()
    basis = payload["parameter_basis"]
    assert payload["status"] == "parameter_pending"
    assert payload["total_candidate_area_mu"] == 169.12
    assert basis["calculation_scope"] == "full_season_scenario"
    assert basis["seasonal_quota_m3_per_mu"] == 460
    # Multiply the underlying area before rounding; the display area is only 169.12.
    assert basis["seasonal_reference_demand_m3"] == 77796.86
    assert payload["total_reference_irrigation_demand_m3"] is None
    assert payload["units"][0]["irrigation_quota_m3_per_mu"] is None
    assert payload["units"][0]["reference_irrigation_demand_m3"] is None


def test_does_not_reuse_draft_scenario_for_another_region_or_bad_quota() -> None:
    params = json.loads(parameters())
    area = json.dumps(evidence()).encode()
    params["region"]["administrative_code"] = "420115"
    with pytest.raises(ValueError, match="do not match"):
        build_result(area, json.dumps(params).encode())

    params = json.loads(parameters())
    params["seasonal_quotas"][0]["value_m3_per_hm2"] = 460
    with pytest.raises(ValueError, match="inconsistent seasonal quota"):
        build_result(area, json.dumps(params).encode())
