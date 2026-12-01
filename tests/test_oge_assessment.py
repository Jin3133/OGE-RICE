from datetime import date

import pytest

from oge_main.application.oge_assessment import (
    AssessmentConfirmation,
    CropContext,
    OgeAssessment,
    RiceAreaReview,
    StageQuotaReview,
    StageReview,
    derive_assessment,
)
from oge_main.infrastructure.oge_candidate_stats import CROPLAND_CANDIDATE, UNIT_ID, OgeVerifiedBatchStats

SOURCE = OgeVerifiedBatchStats(
    unit_id=UNIT_ID, candidate_area_m2=3700, positive_pixels=37, batch_task_name="test-batch"
)


def review(revision: int = 1, quota: float = 12) -> AssessmentConfirmation:
    """Synthetic inputs confined to automated tests, never used in the live case."""
    return AssessmentConfirmation(
        expected_revision=revision,
        reviewed_by="test",
        reason="合成参数测试",
        rice_review=RiceAreaReview(area_m2=2000, evidence="测试用水稻面积"),
        stage_review=StageReview(
            code="heading_flowering",
            start_date=date(2025, 8, 10),
            end_date=date(2025, 8, 20),
            evidence="测试用作物历",
        ),
        quota_review=StageQuotaReview(
            value_m3_per_mu=quota,
            basis="net",
            stage_code="heading_flowering",
            source="测试用分阶段定额",
        ),
    )


def test_candidate_area_automatically_emits_a_separate_water_scenario():
    result = derive_assessment(SOURCE)
    assert result.candidate_area_mu == 5.55
    assert result.rice_review is None
    assert result.reference_demand_m3 is None
    assert result.pending == ["growth_stage", "stage_quota"]
    assert result.rice_area_basis.kind == "remote_planting"
    assert result.candidate_scenario.candidate_area_m2 == 3700
    assert result.candidate_scenario.quota_m3_per_mu == 325
    assert result.candidate_scenario.reference_demand_m3 == 1803.75
    assert result.candidate_scenario.quota_record_id.endswith("middle_rice.flooding.p50")


def test_scenario_uses_cloud_area_and_rejects_inconsistent_pixel_count():
    source = SOURCE.model_copy(update={"candidate_area_m2": 7400, "positive_pixels": 74})
    assert derive_assessment(source).candidate_scenario.reference_demand_m3 == 3607.50
    wrong_count = source.model_copy(update={"positive_pixels": 37})
    with pytest.raises(ValueError, match="云端统计"):
        derive_assessment(wrong_count)


def test_feedback_uses_confirmed_rice_area_and_keeps_source_snapshot():
    before = derive_assessment(SOURCE, review())
    after = derive_assessment(before.source, review(revision=2, quota=16))
    assert before.reference_demand_m3 == 36
    assert after.reference_demand_m3 == 48
    assert after.previous_revision == 2 and after.revision == 3
    assert after.source == before.source
    assert after.candidate_scenario == before.candidate_scenario
    assert after.attention_status == "not_ranked_single_unit"


def test_invalid_rice_area_and_mismatched_quota_do_not_calculate():
    invalid_area = review().model_copy(
        update={"rice_review": RiceAreaReview(area_m2=4000, evidence="测试超面积")}
    )
    with pytest.raises(ValueError, match="不能大于"):
        derive_assessment(SOURCE, invalid_area)
    wrong_stage = review().model_copy(
        update={"quota_review": StageQuotaReview(
            stage_code="reviving", value_m3_per_mu=12, basis="net", source="测试错误阶段"
        )}
    )
    with pytest.raises(ValueError, match="定额必须"):
        derive_assessment(SOURCE, wrong_stage)


def test_confirmed_absence_of_rice_is_not_applicable():
    no_rice = review().model_copy(update={
        "rice_review": RiceAreaReview(area_m2=0, evidence="测试确认无水稻"),
        "stage_review": None,
        "quota_review": None,
    })
    result = derive_assessment(SOURCE, no_rice)
    assert result.status == "not_applicable"
    assert result.pending == []
    assert result.reference_demand_m3 is None
    assert result.candidate_scenario is None


@pytest.mark.parametrize(
    ("crop", "use_cropland", "pending", "expected"),
    [
        ("rice", True, [], 66.60),
        ("rice", False, [], 66.60),
        ("mixed", True, [], 66.60),
        (None, True, [], 66.60),
        (None, False, [], 66.60),
        ("no_rice", True, [], None),
    ],
)
def test_rice_task_uses_remote_planting_area_without_crop_form(crop, use_cropland, pending, expected):
    source = SOURCE.model_copy(update={"candidate_type": CROPLAND_CANDIDATE}) if use_cropland else SOURCE
    inputs = review().model_copy(update={
        "rice_review": None,
        "crop_context": CropContext(status=crop, evidence="测试用范围依据") if crop else None,
    })
    result = derive_assessment(source, inputs)
    assert result.rice_review is None
    assert result.pending == pending
    assert result.reference_demand_m3 == expected
    if expected is not None:
        assert result.rice_area_basis.kind == ("remote_cropland" if use_cropland else "remote_planting")
        assert result.rice_area_basis.area_m2 == 3700
    else:
        assert result.rice_area_basis is None
    if crop == "no_rice":
        assert result.status == "not_applicable"


def test_legacy_snapshot_remains_readable_without_new_fields():
    data = derive_assessment(SOURCE).model_dump(mode="json", exclude={"rice_area_basis", "crop_context"})
    data["pending"] = ["rice_area", "growth_stage", "stage_quota"]
    parsed = OgeAssessment.model_validate(data)
    assert parsed.pending == data["pending"]
    assert parsed.rice_area_basis is None


def test_no_rice_context_conflicts_with_positive_override():
    inputs = review().model_copy(update={
        "crop_context": CropContext(status="no_rice", evidence="测试无稻依据"),
    })
    with pytest.raises(ValueError, match="冲突"):
        derive_assessment(SOURCE, inputs)
