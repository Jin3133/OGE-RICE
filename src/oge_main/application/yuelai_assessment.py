"""Yuelai cloud area, source-backed seasonal quota, and immutable demand snapshots."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from oge_main.application.irrigation_quotas import lookup_quotas
from oge_main.infrastructure.oge_regional_stats import OgeRegionalStats
from oge_main.infrastructure.oge_yuelai import COVERAGE_ID, UNIT_ID

ASSESSMENT_ID = "yuelai-v5"
RESOURCE_TYPE = "oge_assessment"
DEFAULT_QUOTA_ID = "jiangsu-sushuijie-2025-2.tongnan_yangtze_plain.rice.general.p50"


class YuelaiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class YuelaiQuota(YuelaiModel):
    record_id: str
    value_m3_per_mu: float
    scope: Literal["seasonal"] = "seasonal"
    label: str
    standard: str
    source: str


def quota_options() -> list[YuelaiQuota]:
    lookup = lookup_quotas(
        province_code="32", analysis_date=date(2025, 8, 25), scope="seasonal",
        zone_code="tongnan_yangtze_plain",
    )
    return [YuelaiQuota(
        record_id=r.id, value_m3_per_mu=r.value_m3_per_mu,
        label=f"{r.zone_name} · {'常规' if r.level == 'general' else '先进'} · P{r.assurance_pct}",
        standard=f"{r.standard.reference} · {r.source_locator}", source=str(r.standard.source_url),
    ) for r in lookup.records]


def resolve_quota(record_id: str) -> YuelaiQuota:
    result = next((q for q in quota_options() if q.record_id == record_id), None)
    if result is None:
        raise ValueError("请选择适用于悦来的江苏省通南沿江平原区整季定额")
    return result


def boundary_geometry() -> dict[str, Any]:
    root = Path(__file__).resolve().parents[3]
    path = root / "data/boundaries/yuelai/v1/hgz_yuelai_analysis_boundary_v1_wgs84.geojson"
    return json.loads(path.read_text(encoding="utf-8"))["features"][0]["geometry"]


class YuelaiTaskBinding(YuelaiModel):
    draft_id: str
    revision: int = Field(ge=1)
    name: str
    analysis_start: date
    analysis_end: date
    quota_record_id: str
    quota_value_m3_per_mu: float


class YuelaiConfiguration(YuelaiModel):
    task: YuelaiTaskBinding | None = None
    unit_id: str = UNIT_ID
    unit_name: str = "悦来灌区"
    coverage_id: str = COVERAGE_ID
    analysis_date: date = date(2025, 8, 25)
    analysis_year: int = 2025
    season: Literal["single_season_rice"] = "single_season_rice"
    geometry: dict[str, Any]
    default_quota: YuelaiQuota
    quota_options: list[YuelaiQuota]


def configuration() -> YuelaiConfiguration:
    return YuelaiConfiguration(
        geometry=boundary_geometry(), default_quota=resolve_quota(DEFAULT_QUOTA_ID),
        quota_options=quota_options(),
    )


class YuelaiSource(YuelaiModel):
    unit_id: str
    boundary_version: str
    boundary_sha256: str
    analysis_crs: str
    scale_metres: float
    pixel_area_m2: float
    positive_pixels: int
    observed_pixels: int
    candidate_area_m2: float
    valid_observation_area_m2: float
    verification_id: str
    coverage_id: str
    count_method: str
    operation_id: str
    process_id: str | None
    service_name: str
    result_mode: Literal["live_service"] = "live_service"


class YuelaiAssessment(YuelaiModel):
    assessment_id: str = ASSESSMENT_ID
    task: YuelaiTaskBinding | None = None
    unit_name: str = "悦来灌区"
    revision: int = Field(ge=1)
    previous_revision: int | None = None
    updated_at: datetime
    status: Literal["calculated"] = "calculated"
    source: YuelaiSource
    candidate_area_mu: float
    quota: YuelaiQuota
    reference_demand_m3: float
    quota_options: list[YuelaiQuota]
    reviewed_by: str | None = None
    reason: str
    geometry: dict[str, Any]


class YuelaiRevision(YuelaiModel):
    expected_revision: int = Field(ge=1)
    quota_record_id: str
    reviewed_by: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=500)


def derive_assessment(
    source: YuelaiSource, *, revision: int, previous_revision: int | None = None,
    quota_record_id: str = DEFAULT_QUOTA_ID, reviewed_by: str | None = None,
    reason: str = "OGE 云端面积自动匹配江苏适用整季定额",
    assessment_id: str = ASSESSMENT_ID, task: YuelaiTaskBinding | None = None,
) -> YuelaiAssessment:
    quota = resolve_quota(quota_record_id)
    area_mu = Decimal(str(source.candidate_area_m2)) * Decimal(3) / Decimal(2000)
    water = (area_mu * Decimal(str(quota.value_m3_per_mu))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return YuelaiAssessment(
        assessment_id=assessment_id, task=task,
        revision=revision, previous_revision=previous_revision, updated_at=datetime.now(UTC),
        source=source, candidate_area_mu=float(area_mu), quota=quota,
        reference_demand_m3=float(water), quota_options=quota_options(),
        reviewed_by=reviewed_by, reason=reason, geometry=boundary_geometry(),
    )


def source_from_stats(
    stats: OgeRegionalStats, *, operation_id: str, process_id: str | None, service_name: str,
) -> YuelaiSource:
    return YuelaiSource(**stats.to_dict(), operation_id=operation_id, process_id=process_id, service_name=service_name)
