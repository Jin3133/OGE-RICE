"""Validate regional OGE counts and convert their declared grid to scalar areas.

This adapter neither submits computation nor reads or processes raster files.
The calling task supplies the expected unit, boundary version and analysis grid.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Literal


COUNT_METHOD = "filtered_non_nodata_num"


class OgeRegionalStatsError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class OgeRegionalStats:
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
    count_method: Literal["filtered_non_nodata_num"] = COUNT_METHOD

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _finite_number(value: Any, field: str) -> float:
    if type(value) not in (int, float):
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_NUMBER_INVALID", f"{field} must be a finite JSON number"
        )
    try:
        number = float(value)
    except OverflowError as error:
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_NUMBER_INVALID", f"{field} must be finite"
        ) from error
    if not math.isfinite(number):
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_NUMBER_INVALID", f"{field} must be finite"
        )
    return number


def _pixel_count(value: Any, field: str) -> int:
    number = _finite_number(value, field)
    if number < 0 or (isinstance(value, float) and not value.is_integer()):
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_COUNT_INVALID", f"{field} must be a nonnegative integer"
        )
    return int(value)


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_METADATA_INVALID", f"{field} must be a nonempty string"
        )
    return value


def parse_regional_stats(
    payload: Any,
    *,
    expected_unit_id: str,
    boundary_version: str,
    boundary_sha256: str,
    analysis_crs: str,
    scale_metres: float,
) -> OgeRegionalStats:
    """Read one cloud-produced feature against its task's fixed input context.

    Counts must come from the documented non-NoData count method. Area conversion
    assumes the declared square projected grid; no raster statistics run locally.
    """
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_RESULT_INVALID", "OGE must return a FeatureCollection"
        )
    features = payload.get("features")
    if (
        not isinstance(features, list)
        or len(features) != 1
        or not isinstance(features[0], dict)
        or features[0].get("type") != "Feature"
        or not isinstance(features[0].get("properties"), dict)
    ):
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_RESULT_INVALID", "OGE must return exactly one statistic feature"
        )
    values = features[0]["properties"]
    expected = {
        "unit_id": expected_unit_id,
        "boundary_version": boundary_version,
        "boundary_sha256": boundary_sha256,
        "analysis_crs": analysis_crs,
    }
    for field, wanted in expected.items():
        _required_text(wanted, f"expected {field}")
        if _required_text(values.get(field), field) != wanted:
            raise OgeRegionalStatsError(
                "OGE_REGIONAL_CONTEXT_MISMATCH", f"OGE {field} does not match the task"
            )
    if values.get("count_method") != COUNT_METHOD:
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_METHOD_INVALID", "OGE did not return the expected count method"
        )
    expected_scale = _finite_number(scale_metres, "expected scale_metres")
    actual_scale = _finite_number(values.get("scale_metres"), "scale_metres")
    pixel_area = _finite_number(values.get("pixel_area_m2"), "pixel_area_m2")
    expected_pixel_area = expected_scale * expected_scale
    if (
        expected_scale <= 0
        or actual_scale <= 0
        or pixel_area <= 0
        or not math.isfinite(expected_pixel_area)
        or not math.isclose(actual_scale, expected_scale, rel_tol=1e-9, abs_tol=1e-9)
        or not math.isclose(pixel_area, expected_pixel_area, rel_tol=1e-9, abs_tol=1e-9)
    ):
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_GRID_MISMATCH", "OGE pixel area or scale does not match the task grid"
        )
    positive = _pixel_count(values.get("positive_pixels"), "positive_pixels")
    observed = _pixel_count(values.get("observed_pixels"), "observed_pixels")
    if observed == 0 or positive > observed:
        raise OgeRegionalStatsError(
            "OGE_REGIONAL_COUNT_INVALID",
            "Observed pixels must be positive and cover all positive pixels",
        )
    candidate_area = positive * pixel_area
    observed_area = observed * pixel_area
    if not math.isfinite(candidate_area) or not math.isfinite(observed_area):
        raise OgeRegionalStatsError("OGE_REGIONAL_AREA_INVALID", "Converted areas must be finite")
    return OgeRegionalStats(
        unit_id=expected_unit_id,
        boundary_version=boundary_version,
        boundary_sha256=boundary_sha256,
        analysis_crs=analysis_crs,
        scale_metres=actual_scale,
        pixel_area_m2=pixel_area,
        positive_pixels=positive,
        observed_pixels=observed,
        candidate_area_m2=candidate_area,
        valid_observation_area_m2=observed_area,
        verification_id=_required_text(values.get("verification_id"), "verification_id"),
        coverage_id=_required_text(values.get("coverage_id"), "coverage_id"),
    )
