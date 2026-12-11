"""OGE-hosted demand and grading service; this client never calculates demand."""
from __future__ import annotations

import base64
import json
import re
from hashlib import sha256
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from oge_main.infrastructure.oge_candidate_stats import OGE_ORIGIN, OgeStatsError
from oge_main.infrastructure.oge_live_run import (
    GATEWAY,
    PROCESS_ID,
    OgeLiveCredentials,
    _request,
    _result_records,
    _unwrap,
)

SERVICE_NAME = "irrigation_business_v3"
CALCULATION_VERSION = "irrigation-business-v1"
RULES_VERSION = "relative-demand-share-v1"


class CloudModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class IrrigationUnit(CloudModel):
    unit_id: str = Field(min_length=1)
    source_process_id: str = Field(min_length=1)
    positive_pixels: int = Field(ge=0, strict=True)
    observed_pixels: int = Field(gt=0, strict=True)
    pixel_area_m2: float = Field(gt=0)
    candidate_area_m2: float = Field(ge=0)
    candidate_area_mu: float = Field(ge=0)
    valid_observation_area_m2: float = Field(gt=0)
    quota_record_id: str = Field(min_length=1)
    quota_value_m3_per_mu: float = Field(gt=0)
    quota_scope: Literal["seasonal"]
    quota_source_locator: str
    reference_demand_m3: float = Field(ge=0)
    demand_share: float = Field(ge=0, le=1)
    attention_level: Literal["high", "medium", "low"]


class IrrigationResult(CloudModel):
    calculation_version: Literal["irrigation-business-v1"]
    execution_location: Literal["OGE"]
    quota_catalog_version: str
    rules_version: Literal["relative-demand-share-v1"]
    medium_share: float = Field(ge=0, le=1)
    high_share: float = Field(ge=0, le=1)
    formula: Literal["W = A_mu * M_m3_per_mu"]
    unit_count: int = Field(ge=1, le=500)
    total_reference_demand_m3: float = Field(ge=0)
    units: list[IrrigationUnit]


def parameters(source: dict, quota_record_id: str) -> dict:
    """Forward completed OGE statistics and a quota reference, never a local W."""
    process_id = source.get("process_id")
    if not isinstance(process_id, str) or not PROCESS_ID.fullmatch(process_id):
        raise OgeStatsError("OGE_BUSINESS_SOURCE_INVALID", "需水计算缺少原始 OGE 面积任务号")
    unit = {key: source[key] for key in (
        "unit_id", "positive_pixels", "observed_pixels", "pixel_area_m2",
    )}
    unit.update(source_process_id=process_id, quota_record_id=quota_record_id)
    return {"unitsJson": json.dumps([unit], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            "mediumShare": 0.2, "highShare": 0.35}


def request_digest(payload: dict) -> str:
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def parse_result(value: Any, expected: dict) -> IrrigationResult | None:
    if not isinstance(value, dict) or value.get("type") != "FeatureCollection":
        return None
    try:
        features = value["features"]
        if len(features) != 1 or features[0].get("type") != "Feature":
            raise ValueError("expected one business-result feature")
        props = dict(features[0]["properties"])
        # Feature export adds its own id property (also present in the V5 files).
        props.pop("id", None)
        if "units_base64" in props:
            props["units"] = json.loads(base64.b64decode(props.pop("units_base64"), validate=True).decode("utf-8"))
        else:
            props["units"] = json.loads(props.pop("units_json"))
        result = IrrigationResult.model_validate(props)
        if result.unit_count != len(result.units) or not result.medium_share < result.high_share:
            raise ValueError("invalid business result group")
        requested = json.loads(expected["unitsJson"])
        actual = {unit.unit_id: unit for unit in result.units}
        if len(actual) != len(result.units) or set(actual) != {unit["unit_id"] for unit in requested}:
            raise ValueError("business result units differ from request")
        for unit in requested:
            returned = actual[unit["unit_id"]]
            for key in ("source_process_id", "positive_pixels", "observed_pixels", "pixel_area_m2", "quota_record_id"):
                if getattr(returned, key) != unit[key]:
                    raise ValueError("business result source differs from request")
        if result.medium_share != expected["mediumShare"] or result.high_share != expected["highShare"]:
            raise ValueError("business grading rules differ from request")
        return result
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise OgeStatsError("OGE_BUSINESS_OUTPUT_INVALID", "OGE 需水与分级结果未通过参数和来源校验") from exc


def submit_run(credentials: OgeLiveCredentials, payload: dict) -> tuple[str, IrrigationResult | None]:
    data = _unwrap(_request("POST", f"{GATEWAY}/{SERVICE_NAME}/api", credentials, json=payload), credentials)
    if isinstance(data, dict):
        process_id = data.get("processId")
        if isinstance(process_id, str) and PROCESS_ID.fullmatch(process_id):
            return process_id, parse_result(data, payload)
    raise OgeStatsError("OGE_LIVE_SUBMISSION_UNCERTAIN", "OGE 业务计算未返回可追踪任务号，未重复提交")


def poll_run(process_id: str, credentials: OgeLiveCredentials, payload: dict) -> IrrigationResult | None:
    if not PROCESS_ID.fullmatch(process_id):
        raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "无效的 OGE 业务计算任务号")
    data = _unwrap(_request("GET", f"{OGE_ORIGIN}/api/computation-api/process/{process_id}", credentials), credentials)
    ready = False
    for row in _result_records(data):
        record_id = row.get("recordId")
        seen_id = row.get("processId") or (record_id if isinstance(record_id, str) and record_id.startswith("job-") else None)
        if seen_id and seen_id != process_id:
            raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "业务计算返回了其他任务的结果")
        result = parse_result(row, payload)
        if result is not None:
            return result
        info = row.get("jsonResult")
        if isinstance(info, str) and info:
            try:
                info = json.loads(info)
            except ValueError as exc:
                raise OgeStatsError("OGE_BUSINESS_OUTPUT_INVALID", "OGE 业务结果不是有效 JSON") from exc
        result = parse_result(info, payload)
        if result is not None:
            return result
        status = str(row.get("status", "")).lower()
        if status in {"failed", "error", "cancelled", "canceled"} or str(row.get("resultStatus")) == "2":
            raise OgeStatsError("OGE_LIVE_JOB_FAILED", "OGE 报告需水与分级任务失败")
        ready_file = str(row.get("resultFileStatus")) == "1"
        ready |= ready_file or status in {"succeeded", "completed", "success"}
        file_id = row.get("id")
        names = " ".join(str(row.get(k) or "") for k in (
            "format", "fileType", "fileName", "resultName", "algorithmResultName", "name",
        )).lower()
        if ready_file and type(file_id) in (str, int) and str(file_id).isdigit() and re.search(r"(?:^|[ .])(?:geojson|json)(?: |$)", names):
            result = parse_result(_unwrap(_request(
                "GET", f"{OGE_ORIGIN}/api/asset/algorithm-processing-result/download",
                credentials, params={"id": file_id},
            ), credentials), payload)
            if result is not None:
                return result
            raise OgeStatsError("OGE_BUSINESS_OUTPUT_INVALID", "OGE 业务文件没有返回结构化需水结果")
    if ready:
        raise OgeStatsError("OGE_LIVE_OUTPUT_NOT_STRUCTURED", "OGE 业务任务已完成，但尚未返回可读取的 JSON/GeoJSON")
    return None
