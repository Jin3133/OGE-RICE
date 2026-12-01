"""Estimate reference demand with explicit crop and area evidence for the Jiangxia pilot."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from oge_main.application.irrigation_quotas import lookup_quotas
from oge_main.infrastructure.oge_candidate_stats import (
    CROPLAND_CANDIDATE,
    UNIT_ID,
    OgeLiveRunStats,
    OgeVerifiedBatchStats,
)

ASSESSMENT_ID = "jiangxia-v3"
RESOURCE_TYPE = "oge_assessment"
JIANGXIA_2025_QUOTA_M3_PER_MU = 325
JIANGXIA_2025_QUOTA_SOURCE = (
    "https://slt.hubei.gov.cn/fbjd/xxgkml/qtzdgknr/hybz/202011/P020201112415449601917.pdf"
)
STAGE_LABELS = {
    "reviving": "返青期",
    "tillering": "分蘖期",
    "jointing_booting": "拔节孕穗期",
    "heading_flowering": "抽穗开花期",
    "filling_maturity": "灌浆成熟期",
}


class ReviewModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class RiceAreaReview(ReviewModel):
    area_m2: float = Field(ge=0, le=1_000_000)
    evidence: str = Field(min_length=3, max_length=500)


class CropContext(ReviewModel):
    # "rice" means the cropland used for the estimate falls within this season's
    # rice cultivation scope, not merely that the wider irrigation district grows rice.
    status: Literal["rice", "mixed", "no_rice"]
    evidence: str = Field(min_length=3, max_length=500)


class RiceAreaBasis(ReviewModel):
    kind: Literal["remote_planting", "remote_cropland", "manual_override"]
    area_m2: float = Field(ge=0, le=1_000_000)


class StageReview(ReviewModel):
    code: Literal[
        "reviving", "tillering", "jointing_booting", "heading_flowering", "filling_maturity"
    ]
    start_date: date
    end_date: date
    evidence: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def valid_period(self):
        if self.start_date.year != 2025 or self.end_date.year != 2025:
            raise ValueError("请填写与本任务 2025 年影像对应的生育阶段日期")
        if self.start_date > self.end_date:
            raise ValueError("阶段开始日期不能晚于结束日期")
        return self


class StageQuotaReview(ReviewModel):
    value_m3_per_mu: float = Field(gt=0, le=1_000_000)
    basis: Literal["net", "gross"]
    stage_code: Literal[
        "reviving", "tillering", "jointing_booting", "heading_flowering", "filling_maturity"
    ]
    source: str = Field(min_length=3, max_length=500)


class AssessmentInputs(ReviewModel):
    rice_review: RiceAreaReview | None = None
    crop_context: CropContext | None = None
    stage_review: StageReview | None = None
    quota_review: StageQuotaReview | None = None


class AssessmentConfirmation(AssessmentInputs):
    expected_revision: int = Field(ge=1)
    reviewed_by: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=500)


PendingInput = Literal[
    "rice_area",  # Read historical V1–V4 snapshots without altering them.
    "cropland_area", "rice_extent", "growth_stage", "stage_quota",
]


class CandidateScenario(ReviewModel):
    kind: Literal["all_candidates_as_rice"] = "all_candidates_as_rice"
    candidate_area_m2: float = Field(ge=0)
    reference_demand_m3: float = Field(ge=0)
    quota_m3_per_mu: float = Field(default=JIANGXIA_2025_QUOTA_M3_PER_MU, gt=0)
    quota_basis: Literal["net"] = "net"
    quota_standard: Literal["DB42/T 1528.1—2019"] = "DB42/T 1528.1—2019"
    quota_source_url: str = JIANGXIA_2025_QUOTA_SOURCE
    quota_reference: str = "表5及表A.1 · 江汉平原区（Ⅶ区）· 中稻 · 淹灌 · P=50%"
    quota_scope: str = "泡田期及本田生育期；不含秧田期"
    analysis_year: Literal[2025] = 2025
    quota_record_id: str | None = None


class OgeAssessment(AssessmentInputs):
    assessment_id: Literal["jiangxia-v3"] = ASSESSMENT_ID
    revision: int = Field(ge=1)
    previous_revision: int | None = None
    updated_at: datetime
    reviewed_by: str | None = None
    reason: str
    source: OgeVerifiedBatchStats | OgeLiveRunStats = Field(discriminator="result_mode")
    candidate_area_mu: float
    rice_area_basis: RiceAreaBasis | None = None
    status: Literal["confirmation_pending", "calculated", "not_applicable"]
    pending: list[PendingInput]
    reference_demand_m3: float | None = None
    candidate_scenario: CandidateScenario | None = None
    attention_status: Literal["not_ranked_single_unit"] = "not_ranked_single_unit"


def _water_volume_m3(area_m2: float, quota_m3_per_mu: float) -> float:
    water = Decimal(str(area_m2)) * 3 / 2000 * Decimal(str(quota_m3_per_mu))
    return float(water.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def estimate_candidate_scenario(source: OgeVerifiedBatchStats | OgeLiveRunStats) -> CandidateScenario:
    """Use the historical local quota as a scenario, not as a crop classification."""
    if (
        source.unit_id != UNIT_ID
        or source.source != "oge_native"
        or source.candidate_area_m2 != source.positive_pixels * 100
    ):
        raise ValueError("参考情景仅适用于已核验的江夏 10 米云端统计")
    matches = lookup_quotas(
        province_code="42", analysis_date=date(2025, 8, 16), zone_code="jianghan_plain",
        season="middle_rice", method="flooding", assurance_pct=50,
    ).records
    if len(matches) != 1 or matches[0].basis != "net":
        raise ValueError("江夏任务未匹配到唯一的中稻整季净灌溉定额")
    quota = matches[0]
    return CandidateScenario(
        candidate_area_m2=source.candidate_area_m2,
        reference_demand_m3=_water_volume_m3(
            source.candidate_area_m2, quota.value_m3_per_mu
        ),
        quota_m3_per_mu=quota.value_m3_per_mu,
        quota_standard=quota.standard.reference,
        quota_source_url=str(quota.standard.source_url),
        quota_scope=quota.included_period,
        quota_record_id=quota.id,
    )


def derive_assessment(
    source: OgeVerifiedBatchStats | OgeLiveRunStats,
    review: AssessmentConfirmation | None = None,
    *,
    defaults: AssessmentInputs | None = None,
) -> OgeAssessment:
    if review is not None and defaults is not None:
        raise ValueError("复核输入不能同时与默认配置提交")
    inputs = review or defaults or AssessmentInputs()
    area, crop = inputs.rice_review, inputs.crop_context
    stage, quota = inputs.stage_review, inputs.quota_review
    if defaults and area is not None:
        raise ValueError("默认配置不能携带旧版人工修正面积")
    if area and area.area_m2 > source.candidate_area_m2:
        raise ValueError("确认的水稻面积不能大于本次候选区面积；如需补充范围应重新统计")
    if crop and area and (
        (crop.status == "no_rice" and area.area_m2 > 0)
        or (crop.status == "rice" and area.area_m2 == 0)
    ):
        raise ValueError("作物归属与人工修正面积冲突，请先核对")
    if quota and (not stage or quota.stage_code != stage.code):
        raise ValueError("定额必须明确适用于当前确认的水稻生育阶段")

    pending: list[PendingInput] = []
    status = "confirmation_pending"
    demand = None
    basis = None
    if (area is not None and area.area_m2 == 0) or (crop and crop.status == "no_rice"):
        status = "not_applicable"
    else:
        if area is not None:
            basis = RiceAreaBasis(kind="manual_override", area_m2=area.area_m2)
        else:
            # This assessment's task is explicitly for rice. The model counts
            # planting area; crop selection is a task parameter, not a model class.
            basis = RiceAreaBasis(
                kind="remote_cropland" if source.candidate_type == CROPLAND_CANDIDATE else "remote_planting",
                area_m2=source.candidate_area_m2,
            )
        if stage is None:
            pending.append("growth_stage")
        if quota is None:
            pending.append("stage_quota")
        if basis is not None and stage is not None and quota is not None:
            status = "calculated"
            demand = _water_volume_m3(basis.area_m2, quota.value_m3_per_mu)

    return OgeAssessment(
        revision=1 if review is None else review.expected_revision + 1,
        previous_revision=None if review is None else review.expected_revision,
        updated_at=datetime.now(UTC),
        reviewed_by=review.reviewed_by if review else None,
        reason=review.reason if review else (
            ("自动登记本次 OGE 新任务统计；按同区域、同季已登记配置估算，未沿用人工面积"
             if defaults else "自动登记本次 OGE 新任务统计")
            if isinstance(source, OgeLiveRunStats) else "导入已核验的 OGE 云端候选区统计"
        ),
        source=source,
        candidate_area_mu=source.candidate_area_m2 * 3 / 2000,
        rice_review=area,
        crop_context=crop,
        rice_area_basis=basis,
        stage_review=stage,
        quota_review=quota,
        status=status,
        pending=pending,
        reference_demand_m3=demand,
        candidate_scenario=(
            estimate_candidate_scenario(source)
            if status != "not_applicable"
            else None
        ),
    )
