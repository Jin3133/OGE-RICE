"""Fixed Jiangxia personal-service submit/poll adapter. No old-batch fallback."""

from __future__ import annotations

import base64
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

from oge_main.infrastructure.oge_candidate_stats import (
    OGE_ORIGIN,
    SCENES,
    SERVICE_NAME,
    OgeCandidateStats,
    OgeStatsError,
    parse_stats,
)

# Competition developer manual, §3 personal services: use the documented OGE origin.
GATEWAY = f"{OGE_ORIGIN}/api/management/gp-service/process"
GEOJSON_SERVICE_NAME = "jiangxia_candidate_stats_geojson_v4"
GEOJSON_V6_SERVICE_NAME = "jiangxia_candidate_stats_geojson_v6"
RESULT_LIMIT = 256 * 1024
PROCESS_ID = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")


@dataclass(frozen=True)
class OgeLiveCredentials:
    app_key: str = field(repr=False)
    token: str = field(repr=False)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "appKey": self.app_key}


def live_enabled() -> bool:
    # This pilot spends account quota. Enable only on a private or protected server.
    return os.getenv("OGE_JIANGXIA_LIVE_ENABLED") == "1"


def live_service_name() -> str:
    name = os.getenv("OGE_JIANGXIA_LIVE_SERVICE", SERVICE_NAME).strip()
    if name not in {SERVICE_NAME, GEOJSON_SERVICE_NAME, GEOJSON_V6_SERVICE_NAME}:
        raise OgeStatsError("OGE_LIVE_SERVICE_INVALID", "江夏服务名未通过校验", 503)
    return name


def load_credentials() -> OgeLiveCredentials:
    if not live_enabled():
        raise OgeStatsError("OGE_LIVE_DISABLED", "江夏新任务未在此服务实例启用", 503)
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
        raise OgeStatsError("OGE_LIVE_AUTH_REQUIRED", "OGE 令牌不完整，请刷新本机鉴权后再提交", 503)
    try:
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except (ValueError, TypeError) as exc:
        raise OgeStatsError("OGE_LIVE_AUTH_REQUIRED", "OGE 令牌格式无效", 503) from exc
    expiry = claims.get("exp") if isinstance(claims, dict) else None
    if isinstance(expiry, (int, float)) and expiry <= time.time():
        raise OgeStatsError("OGE_LIVE_AUTH_EXPIRED", "OGE 令牌已过期，请刷新本机鉴权", 503)
    return OgeLiveCredentials(app_key=key, token=token)


def _request(method: str, url: str, credentials: OgeLiveCredentials, **kw: Any) -> Any:
    try:
        with requests.request(
            method, url, headers=credentials.headers, stream=True, allow_redirects=False,
            timeout=(8, 30 if method == "GET" else 120), **kw,
        ) as response:
            if response.status_code in (401, 403):
                raise OgeStatsError("OGE_LIVE_AUTH_REJECTED", "OGE 未接受当前令牌或应用授权", 401)
            if response.status_code != 200:
                raise OgeStatsError("OGE_LIVE_HTTP", f"OGE 返回 HTTP {response.status_code}")
            content = bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                content.extend(chunk)
                if len(content) > RESULT_LIMIT:
                    raise OgeStatsError("OGE_LIVE_OUTPUT_INVALID", "OGE 返回超出预期大小的文件")
    except requests.exceptions.SSLError as exc:
        raise OgeStatsError(
            "OGE_LIVE_TLS_ERROR",
            "OGE 接口的 HTTPS 连接未能通过校验；请核对平台地址和证书，未收到任务响应",
        ) from exc
    except requests.RequestException as exc:
        if method == "POST":
            raise OgeStatsError(
                "OGE_LIVE_SUBMISSION_UNCERTAIN",
                "与 OGE 的提交连接中断；任务可能已创建，请先核对 OGE 任务中心，不要直接重试",
            ) from exc
        raise OgeStatsError("OGE_LIVE_POLL_UNAVAILABLE", "读取 OGE 任务状态失败") from exc
    try:
        return json.loads(content)
    except ValueError as exc:
        raise OgeStatsError("OGE_LIVE_OUTPUT_INVALID", "OGE 没有返回 JSON 或 GeoJSON") from exc


def _brief_platform_message(payload: dict, credentials: OgeLiveCredentials) -> str:
    raw = payload.get("msg") or payload.get("message")
    if not isinstance(raw, str):
        return ""
    for secret in (credentials.app_key, credentials.token):
        if secret:
            raw = raw.replace(secret, "[已脱敏]")
    raw = re.sub(r"(?i)\bBearer\s+[^\s,;]+|\bapk\.[A-Za-z0-9_-]+", "[已脱敏]", raw)
    raw = re.sub(r"\beyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)?", "[已脱敏]", raw)
    raw = re.sub(r"https?://\S+", "[链接已省略]", raw)
    return " ".join(raw.split())[:180]


def _unwrap(payload: Any, credentials: OgeLiveCredentials) -> Any:
    if not isinstance(payload, dict):
        raise OgeStatsError("OGE_LIVE_OUTPUT_INVALID", "OGE 返回了无法识别的结果")
    if "code" in payload:
        code = str(payload["code"])
        if code in {"401", "403", "40003"}:
            raise OgeStatsError("OGE_LIVE_AUTH_REJECTED", "OGE 判定令牌失效或应用未授权", 401)
        if code not in {"0", "200", "20000"}:
            code_label = code if re.fullmatch(r"[0-9]{1,8}", code) else "未知"
            detail = _brief_platform_message(payload, credentials)
            message = f"OGE 拒绝请求，业务码 {code_label}"
            raise OgeStatsError("OGE_LIVE_UPSTREAM_REJECTED", f"{message}：{detail}" if detail else message)
        return payload.get("data")
    return payload


def _stat_record(value: Any) -> OgeCandidateStats | None:
    if isinstance(value, dict) and (
        value.get("type") == "FeatureCollection" or "positive_pixels" in value
        or "candidate_area_m2" in value
    ):
        return parse_stats(value)
    return None


def submit_run(credentials: OgeLiveCredentials) -> tuple[str | None, OgeCandidateStats | None]:
    data = _unwrap(
        _request("POST", f"{GATEWAY}/{live_service_name()}/api", credentials, json=SCENES),
        credentials,
    )
    if isinstance(data, dict):
        process_id = data.get("processId")
        if process_id is not None and (
            not isinstance(process_id, str) or not PROCESS_ID.fullmatch(process_id)
        ):
            raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "OGE 未返回可用任务号")
        stats = _stat_record(data)
        if stats is not None or process_id:
            return process_id, stats
    raise OgeStatsError("OGE_LIVE_NO_RESULT_OR_JOB", "OGE 没有返回统计或可追踪的任务号")


def _result_records(value: Any, depth: int = 0):
    if depth > 3:
        return
    if isinstance(value, dict):
        yield value
        for key in ("resultList", "results", "records", "result", "data"):
            yield from _result_records(value.get(key), depth + 1)
    elif isinstance(value, list):
        for item in value:
            yield from _result_records(item, depth + 1)


def poll_run(process_id: str, credentials: OgeLiveCredentials) -> OgeCandidateStats | None:
    """Return None while status is nonterminal; a ready TIF is not a statistics result."""
    if not PROCESS_ID.fullmatch(process_id):
        raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "无效的 OGE 任务号")
    data = _unwrap(
        _request("GET", f"{OGE_ORIGIN}/api/computation-api/process/{process_id}", credentials),
        credentials,
    )
    ready = False
    raster_only = False
    for row in _result_records(data):
        # OGE's result record uses recordId for its job-* identifier, separately from numeric id.
        record_id = row.get("recordId")
        seen_id = row.get("processId") or (
            record_id if isinstance(record_id, str) and record_id.startswith("job-") else None
        )
        if seen_id and seen_id != process_id:
            raise OgeStatsError("OGE_LIVE_PROCESS_INVALID", "返回的统计与本次任务号不一致")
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
            raise OgeStatsError("OGE_LIVE_JOB_FAILED", "OGE 报告该任务失败或取消")
        is_ready_file = str(row.get("resultFileStatus")) == "1"
        ready |= is_ready_file or status in {"succeeded", "completed", "success"}
        # Only read an explicitly structured result of this process, from the fixed OGE origin.
        file_id = row.get("id")
        names = " ".join(str(row.get(k) or "") for k in (
            "format", "fileType", "fileName", "resultName", "algorithmResultName", "name",
        )).lower()
        raster_only |= is_ready_file and bool(re.search(r"(?:^|[ .])(?:tiff?)(?: |$)", names))
        if is_ready_file and type(file_id) in (str, int) and str(file_id).isdigit() and (
            re.search(r"(?:^|[ .])(?:geojson|json)(?: |$)", names)
        ):
            result = _request(
                "GET", f"{OGE_ORIGIN}/api/asset/algorithm-processing-result/download",
                credentials, params={"id": file_id},
            )
            return parse_stats(_unwrap(result, credentials))
    if ready:
        raise OgeStatsError(
            "OGE_LIVE_OUTPUT_NOT_STRUCTURED",
            "OGE 任务已完成，但只返回 TIF，未返回面积 JSON/GeoJSON；未更新需水"
            if raster_only else "OGE 任务已完成，但没有返回可校验的面积 JSON/GeoJSON；未更新需水",
        )
    return None
