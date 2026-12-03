"""Submit and retrieve the fixed Yuelai OGE personal service, without batch fallback."""
from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from oge_main.infrastructure.oge_candidate_stats import OGE_ORIGIN, OgeStatsError
from oge_main.infrastructure.oge_live_run import (
    GATEWAY, PROCESS_ID, OgeLiveCredentials, _request, _result_records, _unwrap,
)
from oge_main.infrastructure.oge_regional_stats import OgeRegionalStats, parse_regional_stats

SERVICE_NAME = "yuelai_candidate_stats_v5"
COVERAGE_ID = "T51SUR_20250825T023611"
UNIT_ID = "HGZ_YUELAI"
BOUNDARY_VERSION = "yuelai-affine-6gcp-v1"
BOUNDARY_SHA256 = "660349578051fc8712bb3e02cea101459c80d69f8d14a80325fc7869c1ba5c07"
PARAMETERS = {"coverageID": COVERAGE_ID, "ndviThreshold": 0.25}


def live_enabled() -> bool:
    return os.getenv("OGE_YUELAI_LIVE_ENABLED") == "1"


def live_service_name() -> str:
    # Keep this application bound to its reviewed service and full Yuelai boundary.
    name = os.getenv("OGE_YUELAI_LIVE_SERVICE", SERVICE_NAME).strip()
    if name != SERVICE_NAME:
        raise OgeStatsError("OGE_YUELAI_SERVICE_INVALID", "悦来服务名称未通过校验", 503)
    return name


def load_credentials() -> OgeLiveCredentials:
    if not live_enabled():
        raise OgeStatsError("OGE_YUELAI_DISABLED", "悦来云端任务尚未在服务端启用", 503)
    key = os.getenv("OGE_APP_KEY", "").strip()
    token = os.getenv("OGE_SESSION_TOKEN", "").strip()
    if not key and not token:
        path = Path.home() / ".config" / "oge-main" / "jiangxia-smoke.json"
        try:
            info = path.stat()
            if path.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o777 != 0o600:
                raise ValueError("unsafe credential file")
            data = json.loads(path.read_text(encoding="utf-8"))
            key, token = data["app_key"].strip(), data["token"].strip()
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
            raise OgeStatsError("OGE_LIVE_AUTH_REQUIRED", "请在服务端配置 OGE 鉴权", 503) from exc
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    parts = token.split(".")
    if not key or len(parts) != 3 or not all(re.fullmatch(r"[A-Za-z0-9_-]+", x) for x in parts):
        raise OgeStatsError("OGE_LIVE_AUTH_REQUIRED", "OGE 令牌不完整，请刷新本机鉴权", 503)
    try:
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except (ValueError, TypeError) as exc:
        raise OgeStatsError("OGE_LIVE_AUTH_REQUIRED", "OGE 令牌格式无效", 503) from exc
    expiry = claims.get("exp") if isinstance(claims, dict) else None
    if isinstance(expiry, (int, float)) and expiry <= time.time():
        raise OgeStatsError("OGE_LIVE_AUTH_EXPIRED", "OGE 令牌已过期，请刷新本机鉴权", 503)
    return OgeLiveCredentials(app_key=key, token=token)


def _stat_record(value: Any) -> OgeRegionalStats | None:
    if not isinstance(value, dict):
        return None
    if value.get("type") != "FeatureCollection" and "positive_pixels" not in value:
        return None
    if value.get("type") != "FeatureCollection":
        value = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": value}]}
    stats = parse_regional_stats(
        value, expected_unit_id=UNIT_ID, boundary_version=BOUNDARY_VERSION,
        boundary_sha256=BOUNDARY_SHA256, analysis_crs="EPSG:32651", scale_metres=10.0,
    )
    if stats.coverage_id != COVERAGE_ID:
        raise OgeStatsError("OGE_YUELAI_SOURCE_MISMATCH", "返回影像与本次悦来任务不一致")
    return stats


def submit_run(credentials: OgeLiveCredentials) -> tuple[str | None, OgeRegionalStats | None]:
    data = _unwrap(_request(
        "POST", f"{GATEWAY}/{live_service_name()}/api", credentials, json=PARAMETERS,
    ), credentials)
    if isinstance(data, dict):
        process_id = data.get("processId")
        if process_id is not None and (
            not isinstance(process_id, str) or not PROCESS_ID.fullmatch(process_id)
        ):
            raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "OGE 未返回可用任务号")
        stats = _stat_record(data)
        if stats is not None or process_id:
            return process_id, stats
    raise OgeStatsError("OGE_LIVE_NO_RESULT_OR_JOB", "OGE 没有返回统计或可追踪任务号")


def poll_run(process_id: str, credentials: OgeLiveCredentials) -> OgeRegionalStats | None:
    if not PROCESS_ID.fullmatch(process_id):
        raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "无效的 OGE 任务号")
    data = _unwrap(_request(
        "GET", f"{OGE_ORIGIN}/api/computation-api/process/{process_id}", credentials,
    ), credentials)
    ready = False
    for row in _result_records(data):
        record_id = row.get("recordId")
        seen_id = row.get("processId") or (
            record_id if isinstance(record_id, str) and record_id.startswith("job-") else None
        )
        if seen_id and seen_id != process_id:
            raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "返回统计与本次任务号不一致")
        if (stats := _stat_record(row)) is not None:
            return stats
        info = row.get("jsonResult")
        if isinstance(info, str) and info:
            try:
                info = json.loads(info)
            except ValueError as exc:
                raise OgeStatsError("OGE_LIVE_OUTPUT_INVALID", "OGE 结构化结果不是有效 JSON") from exc
        if (stats := _stat_record(info)) is not None:
            return stats
        status = str(row.get("status", "")).lower()
        if status in {"failed", "error", "cancelled", "canceled"}:
            raise OgeStatsError("OGE_LIVE_JOB_FAILED", "OGE 报告任务失败或取消")
        is_ready_file = str(row.get("resultFileStatus")) == "1"
        ready |= is_ready_file or status in {"succeeded", "completed", "success"}
        file_id = row.get("id")
        names = " ".join(str(row.get(k) or "") for k in (
            "format", "fileType", "fileName", "resultName", "algorithmResultName", "name",
        )).lower()
        if is_ready_file and type(file_id) in (str, int) and str(file_id).isdigit() and (
            re.search(r"(?:^|[ .])(?:geojson|json)(?: |$)", names)
        ):
            payload = _unwrap(_request(
                "GET", f"{OGE_ORIGIN}/api/asset/algorithm-processing-result/download",
                credentials, params={"id": file_id},
            ), credentials)
            stats = _stat_record(payload)
            if stats is not None:
                return stats
            raise OgeStatsError("OGE_LIVE_OUTPUT_INVALID", "本次任务文件中没有悦来面积统计")
    if ready:
        raise OgeStatsError("OGE_LIVE_OUTPUT_NOT_STRUCTURED", "OGE 任务已完成，尚未返回可读取的面积 JSON/GeoJSON")
    return None
