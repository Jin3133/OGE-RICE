import json

import pytest

from oge_main.infrastructure.oge_regional_stats import (
    OgeRegionalStatsError,
    parse_regional_stats,
)


CONTEXT = {
    "expected_unit_id": "HGZ_YUELAI",
    "boundary_version": "yuelai-affine-6gcp-v1",
    "boundary_sha256": "6" * 64,
    "analysis_crs": "EPSG:32651",
    "scale_metres": 10.0,
}


def _payload(**changes):
    properties = {
        "unit_id": CONTEXT["expected_unit_id"],
        "boundary_version": CONTEXT["boundary_version"],
        "boundary_sha256": CONTEXT["boundary_sha256"],
        "analysis_crs": CONTEXT["analysis_crs"],
        "scale_metres": 10.0,
        "pixel_area_m2": 100.0,
        "positive_pixels": 345_678.0,
        "observed_pixels": 900_000.0,
        "verification_id": "yuelai-area-v4",
        "coverage_id": "T51SUR_20250814T023131",
        "count_method": "filtered_non_nodata_num",
        **changes,
    }
    return {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": properties, "geometry": None}],
    }


def test_accepts_region_larger_than_jiangxia_and_converts_only_cloud_counts():
    result = parse_regional_stats(_payload(), **CONTEXT)
    assert result.positive_pixels == 345_678
    assert result.observed_pixels == 900_000
    assert result.candidate_area_m2 == 34_567_800.0
    assert result.valid_observation_area_m2 == 90_000_000.0
    assert result.unit_id == "HGZ_YUELAI"
    assert json.loads(json.dumps(result.to_dict(), allow_nan=False))["coverage_id"] == (
        "T51SUR_20250814T023131"
    )


@pytest.mark.parametrize("field", ["positive_pixels", "observed_pixels"])
@pytest.mark.parametrize("value", ["NaN", float("nan"), float("inf"), -1, 1.5, True])
def test_rejects_invalid_counts_without_substituting_zero(field, value):
    with pytest.raises(OgeRegionalStatsError):
        parse_regional_stats(_payload(**{field: value}), **CONTEXT)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("unit_id", "JX1K_R07C05_SW"),
        ("boundary_version", "another-boundary"),
        ("boundary_sha256", "a" * 64),
        ("analysis_crs", "EPSG:32650"),
        ("scale_metres", 20),
        ("pixel_area_m2", 400),
        ("count_method", "sum"),
    ],
)
def test_rejects_context_or_grid_from_another_task(field, value):
    with pytest.raises(OgeRegionalStatsError):
        parse_regional_stats(_payload(**{field: value}), **CONTEXT)


def test_zero_positive_pixels_with_valid_observation_is_a_real_zero_area():
    result = parse_regional_stats(_payload(positive_pixels=0, observed_pixels=23), **CONTEXT)
    assert result.candidate_area_m2 == 0
    assert result.valid_observation_area_m2 == 2300


@pytest.mark.parametrize(
    "changes", [{"observed_pixels": 0}, {"positive_pixels": 101, "observed_pixels": 100}]
)
def test_rejects_empty_observation_or_positive_count_above_observed_count(changes):
    with pytest.raises(OgeRegionalStatsError):
        parse_regional_stats(_payload(**changes), **CONTEXT)


def test_multiple_statistic_features_are_not_silently_combined():
    payload = _payload()
    payload["features"] *= 2
    with pytest.raises(OgeRegionalStatsError):
        parse_regional_stats(payload, **CONTEXT)
