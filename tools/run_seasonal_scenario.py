"""Record the YUELAI-REVIEW-01 full-season scenario without confirming draft rice area."""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from pathlib import Path

CENT = Decimal("0.01")
SCENARIO_ID = "yuelai-review-01-full-season-p50-v1"


def build_result(evidence: bytes, agronomy: bytes) -> dict:
    area = json.loads(evidence, parse_float=Decimal)
    params = json.loads(agronomy, parse_float=Decimal)
    if (
        area["review_id"] != "YUELAI-REVIEW-01"
        or area["status"] != "verification_pending"
        or area["official_irrigation_unit"] is not False
        or area["confirmed_rice_area_m2"] is not None
        or area["season_year"] is not None
        or params["region"]["administrative_code"] != "320614"
        or params["region"]["irrigation_zone"] != "通南沿江平原区"
        or params["crop"] != "rice"
        or params["season"] != "single_season_rice"
    ):
        raise ValueError("inputs do not match the draft YueLai review-window scenario")

    [basis] = [
        item for item in params["seasonal_quotas"]
        if item["assurance_probability"] == "P50" and item["level"] == "general"
    ]
    [source] = [item for item in params["sources"] if "DB32/T 3817—2025" in item["title"]]
    quota = Decimal(str(basis["value_m3_per_mu"]))
    area_m2 = Decimal(str(area["annotated_area_m2_draft"]))
    window_m2 = Decimal(str(area["window_area_m2_draft"]))
    if (
        not all(x.is_finite() for x in (quota, area_m2, window_m2))
        or not 0 < area_m2 <= window_m2
        or quota <= 0
        or quota * 15 != Decimal(str(basis["value_m3_per_hm2"]))
    ):
        raise ValueError("invalid draft area or inconsistent seasonal quota units")

    area_mu = area_m2 * 3 / 2000
    area_display = float(area_mu.quantize(CENT, rounding=ROUND_HALF_UP))
    demand = float((area_mu * quota).quantize(CENT, rounding=ROUND_HALF_UP))
    statement = "历史标注面积尚待核实，年份未确认；仅给出全生育期情景估算，不代表阶段需水或实际取供水。"
    return {
        "task_id": SCENARIO_ID,
        "result_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "status": "parameter_pending",
        "business_scope": "悦来灌区核查窗口 01（非正式灌片）",
        "crop_type": "rice",
        "model_target": "rice_field_candidate",
        "growth_stage": "not_applicable",
        "calculation_formula": "W_scenario_m3 = A_annotation_m2 * 3 / 2000 * M_full_season_m3_per_mu",
        "total_candidate_area_mu": area_display,
        "total_reference_irrigation_demand_m3": None,
        "parameter_basis": {
            "calculation_scope": "full_season_scenario",
            "region": params["region"]["name"],
            "irrigation_zone": params["region"]["irrigation_zone"],
            "parameter_set_id": params["parameter_set_id"],
            "parameter_set_sha256": sha256(agronomy).hexdigest(),
            "season_year": None,
            "seasonal_quota_m3_per_mu": float(quota),
            "seasonal_quota_assurance_probability": basis["assurance_probability"],
            "seasonal_quota_level": basis["level"],
            "seasonal_quota_source": source["title"],
            "seasonal_quota_source_url": source["url"],
            "seasonal_reference_demand_m3": demand,
            "stage_quota_status": "missing",
            "statement": statement,
        },
        "units": [{
            "unit_id": area["review_id"],
            "unit_name": "悦来灌区核查窗口 01",
            "candidate_area_m2": float(area_m2),
            "candidate_area_mu": area_display,
            "growth_stage": "not_applicable",
            "reference_irrigation_demand_m3": None,
            "area_source": "historical_annotation_unverified",
            "attention_level": "not_applicable",
            "quality_statement": statement,
            "remote_sensing_evidence": {
                "review_id": area["review_id"],
                "center_lon_lat_wgs84": [float(value) for value in area["center_lon_lat_wgs84"]],
                "evidence_sha256": sha256(evidence).hexdigest(),
                "mask_sha256": area["mask_sha256"],
            },
        }],
        "limitations": [statement, "核查窗口不是官方灌片边界。"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("agronomy", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = build_result(args.evidence.read_bytes(), args.agronomy.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Make the complete snapshot visible to the results API in one operation; never overwrite v1.
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        staged = Path(tmp) / "snapshot.json"
        staged.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        args.output.hardlink_to(staged)
    print(f"{SCENARIO_ID}: {result['parameter_basis']['seasonal_reference_demand_m3']:.2f} m³")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
