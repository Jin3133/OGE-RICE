"""Boundary and crop-calendar recommendations for a task's actual geometry."""

from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Self

from fastapi import Depends
from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oge_main.api.contracts import ApiModel, GrowthStageRecommendation, TaskDraftGeometry
from oge_main.api.dependencies import get_database_session
from oge_main.api.errors import ApiProblem
from oge_main.application.irrigation_quotas import RiceSeason

DATA_ROOT = Path(__file__).resolve().parents[4] / "data" / "reference" / "agronomy"
CALENDARS = {"420115": "jiangxia-rice-calendar-v1.json", "320614": "haimen-rice-v1.json"}
MAX_POSITIONS = 50_000


class ScopeRecommendationRequest(ApiModel):
    geometry: TaskDraftGeometry
    start_date: date | None = None
    end_date: date | None = None
    season: RiceSeason | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("开始日期须早于或等于结束日期")
        return self


class ScopeRecommendationResponse(ApiModel):
    region_name: str | None = None
    administrative_code: str | None = None
    province_code: str | None = None
    province_name: str | None = None
    zone_code: str | None = None
    zone_name: str | None = None
    recommended_season: RiceSeason | None = None
    recommended_stage: GrowthStageRecommendation | None = None
    matching_stages: list[GrowthStageRecommendation] = Field(default_factory=list)
    recommendation_note: str | None = None
    source_url: str | None = None


@lru_cache
def _dataset(filename: str) -> dict[str, Any]:
    return json.loads((DATA_ROOT / filename).read_text(encoding="utf-8"))


def _scope_bounds(geometry: TaskDraftGeometry) -> tuple[float, float, float, float]:
    polygons = [geometry.coordinates] if geometry.type == "Polygon" else geometry.coordinates
    min_x, min_y, max_x, max_y = math.inf, math.inf, -math.inf, -math.inf
    count = 0
    for polygon in polygons:
        if not isinstance(polygon, list) or not polygon:
            raise ValueError("分析范围需要闭合的面边界")
        for ring in polygon:
            if not isinstance(ring, list) or len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("分析范围需要闭合的面边界")
            for position in ring:
                count += 1
                if count > MAX_POSITIONS:
                    raise ValueError("分析范围节点过多，请简化边界后重试")
                if (not isinstance(position, list) or len(position) not in (2, 3)
                        or any(not isinstance(value, (int, float)) or isinstance(value, bool)
                               or not math.isfinite(value) for value in position)):
                    raise ValueError("分析范围坐标无效")
                x, y = position[:2]
                if not (-180 <= x <= 180 and -90 <= y <= 90):
                    raise ValueError("分析范围须使用 WGS 84 经纬度")
                min_x, min_y, max_x, max_y = min(min_x, x), min(min_y, y), max(max_x, x), max(max_y, y)
    if min_x >= max_x or min_y >= max_y:
        raise ValueError("分析范围面积必须大于 0")
    return min_x, min_y, max_x, max_y


def _geometry_expr(geometry: dict[str, Any]):
    return func.ST_SetSRID(func.ST_Force2D(func.ST_GeomFromGeoJSON(json.dumps(geometry))), 4326)


def _covering_features(session: Session, filename: str, scope, bounds) -> list[dict[str, Any]]:
    west, south, east, north = bounds
    padding = 1e-8
    candidates = [
        feature for feature in _dataset(filename)["features"]
        if feature["bbox"][0] - padding <= west and feature["bbox"][1] - padding <= south
        and feature["bbox"][2] + padding >= east and feature["bbox"][3] + padding >= north
    ]
    if not candidates:
        return []
    checks = []
    for feature in candidates:
        boundary = func.ST_CollectionExtract(func.ST_MakeValid(_geometry_expr(feature["geometry"])), 3)
        # Allow the sub-millimetre variation of a GeoJSON save or map projection round trip.
        checks.append(func.ST_Covers(func.ST_Buffer(boundary, padding), scope))
    matched = session.execute(select(*checks)).one()
    return [feature["properties"] for feature, covers in zip(candidates, matched, strict=True) if covers]


def _calendar_recommendation(result: ScopeRecommendationResponse, payload: ScopeRecommendationRequest) -> None:
    calendar_path = CALENDARS.get(result.administrative_code or "")
    if calendar_path is None:
        result.recommendation_note = "这个范围还没有地区作物历。可以自行选阶段或使用整季定额。"
        return
    regional = _dataset(calendar_path)
    calendar = regional["crop_calendar"]
    season = regional["season"]
    result.recommended_season = season
    evidence = next(
        (source for source in regional["sources"] if source["applies_to"] == "区域作物历证据"),
        regional["sources"][0],
    )
    result.source_url = evidence["url"]
    start = payload.start_date or payload.end_date
    end = payload.end_date or payload.start_date
    if start is None or end is None:
        return
    if payload.season and payload.season != season:
        result.recommendation_note = "现有地区作物历适用于建议稻季。可以切换稻季查看阶段。"
        return
    if start.year != end.year:
        result.recommendation_note = "所选日期跨年。可以按年度分别设置分析时段。"
        return
    for stage in calendar["stages"]:
        stage_start = date.fromisoformat(stage["start"]).replace(year=start.year)
        stage_end = date.fromisoformat(stage["end"]).replace(year=start.year)
        if stage_start <= end and stage_end >= start:
            result.matching_stages.append(GrowthStageRecommendation(
                code=stage["code"], name=stage["name"], start=stage_start, end=stage_end,
                requires_user_confirmation=bool(calendar["requires_user_confirmation"]),
            ))
    if len(result.matching_stages) == 1:
        match = result.matching_stages[0]
        if match.start <= start and end <= match.end:
            result.recommended_stage = match
    if result.recommended_stage:
        result.recommendation_note = calendar["evidence_note"]
    elif result.matching_stages:
        result.recommendation_note = "所选日期跨出单一阶段窗口。可以缩短日期或按整季测算。"
    else:
        result.recommendation_note = "所选日期未匹配到已收录的阶段窗口。可以按当地苗情手动选择。"


def recommend_scope(
    payload: ScopeRecommendationRequest,
    session: Annotated[Session, Depends(get_database_session)],
) -> ScopeRecommendationResponse:
    try:
        bounds = _scope_bounds(payload.geometry)
        geometry = _geometry_expr(payload.geometry.model_dump(mode="json"))
        if not session.scalar(select(func.ST_IsValid(geometry))):
            raise ValueError("分析范围边界有交叉，请调整后重试")
        districts = _covering_features(session, "scope-districts-v1.json", geometry, bounds)
        district = districts[0] if len(districts) == 1 else None
        if district:
            code = district["code"][:2]
            provinces = [f["properties"] for f in _dataset("scope-provinces-v1.json")["features"]
                         if f["properties"]["code"] == code]
        else:
            provinces = _covering_features(session, "scope-provinces-v1.json", geometry, bounds)
        province = provinces[0] if len(provinces) == 1 else None
        if not province:
            return ScopeRecommendationResponse(
                recommendation_note="所选范围未匹配到单一省份。请缩小范围或在参数页手动选择。",
            )
        result = ScopeRecommendationResponse(
            region_name=district["name"] if district else province["name"],
            administrative_code=district["code"] if district else None,
            province_code=province["code"],
            province_name=province["name"],
            zone_code=district["quota_zone_code"] if district else None,
            zone_name=district["quota_zone_name"] if district else None,
        )
        _calendar_recommendation(result, payload)
        return result
    except (OSError, json.JSONDecodeError, SQLAlchemyError) as error:
        raise ApiProblem(503, "SCOPE_DATA_UNAVAILABLE", "地区推荐数据暂不可用") from error
    except ValueError as error:
        raise ApiProblem(422, "INVALID_TASK_SCOPE", str(error)) from error
