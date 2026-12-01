"""Call the personal OGE service; no raster or local catalog is read."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import requests
from pydantic import BaseModel, ConfigDict, Field

OGE_ORIGIN = "https://openge.org.cn"
SERVICE_NAME = "jiangxia_candidate_stats_v3"
UNIT_ID = "JX1K_R07C05_SW"
SEASONAL_VEGETATION_CANDIDATE = "seasonal_vegetation_candidate"
CROPLAND_CANDIDATE = "cropland_candidate"
BATCH_URL = f"{OGE_ORIGIN}/api/asset/batch-result/downloadBatchResult"
MAX_BATCH_BYTES = 64 * 1024
SCENES = {
    "augustCoverageID": "T50RKU_20250816T025529",
    "octoberCoverageID": "T50RKU_20251005T025529",
}


class OgeStatsError(Exception):
    def __init__(self, code: str, message: str, status: int = 502):
        super().__init__(message)
        self.code = code
        self.status = status


class OgeCandidateStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit_id: str
    positive_pixels: int = Field(ge=0, le=10_000)
    candidate_area_m2: float = Field(ge=0, le=1_000_000)
    source: str = "oge_native"
    mask_version: str = "v3"
    candidate_type: Literal["seasonal_vegetation_candidate", "cropland_candidate"] = (
        SEASONAL_VEGETATION_CANDIDATE
    )


class OgeVerifiedBatchStats(OgeCandidateStats):
    result_mode: Literal["verified_batch"] = "verified_batch"
    batch_task_name: str


class OgeLiveRunStats(OgeCandidateStats):
    result_mode: Literal["live_service"] = "live_service"
    operation_id: str
    process_id: str | None = None
    service_name: str | None = None


class BatchReference(BaseModel):
    """Server-managed pointer to the completed Jiangxia V3 GeoJSON."""

    model_config = ConfigDict(extra="forbid")

    result_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    user_uuid: str = Field(pattern=r"^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$")
    task_name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")


def load_verified_batch() -> BatchReference:
    keys = {
        "result_id": "OGE_JIANGXIA_BATCH_RESULT_ID",
        "user_uuid": "OGE_JIANGXIA_BATCH_USER_UUID",
        "task_name": "OGE_JIANGXIA_BATCH_TASK_NAME",
    }
    config = {k: os.getenv(v, "").strip() for k, v in keys.items()}
    try:
        if not any(config.values()):
            path = Path.home() / ".config" / "oge-main" / "jiangxia-verified-batch.json"
            if path.is_symlink() or path.stat().st_mode & 0o077:
                raise ValueError("Batch reference is not private.")
            return BatchReference.model_validate_json(path.read_text(encoding="utf-8"))
        return BatchReference.model_validate(config)
    except (OSError, ValueError) as exc:
        raise OgeStatsError(
            "OGE_STATS_BATCH_NOT_CONFIGURED", "No valid verified OGE batch is configured", 503
        ) from exc


def fetch_verified_batch() -> OgeVerifiedBatchStats:
    batch = load_verified_batch()
    # This is the same result-download GET used by OGE's own batch task page.
    # It reads only the fixed, server-configured artifact; no ad hoc URLs or jobs.
    try:
        with requests.get(
            BATCH_URL,
            params={"id": batch.result_id, "userUuid": batch.user_uuid},
            timeout=(8, 20),
            allow_redirects=False,
            stream=True,
        ) as response:
            if response.status_code != 200:
                raise OgeStatsError(
                    "OGE_STATS_BATCH_UNAVAILABLE", f"OGE batch returned HTTP {response.status_code}"
                )
            contents = bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                if len(contents) + len(chunk) > MAX_BATCH_BYTES:
                    raise OgeStatsError(
                        "OGE_STATS_BATCH_INVALID", "OGE batch result exceeds the expected size"
                    )
                contents.extend(chunk)
    except requests.Timeout as exc:
        raise OgeStatsError("OGE_STATS_TIMEOUT", "OGE did not respond in time", 504) from exc
    except requests.RequestException as exc:
        raise OgeStatsError("OGE_STATS_UNREACHABLE", "Could not reach OGE") from exc
    try:
        obj = json.loads(contents)
    except (ValueError, UnicodeError) as exc:
        raise OgeStatsError("OGE_STATS_BATCH_INVALID", "OGE did not return a GeoJSON file") from exc
    if not isinstance(obj, dict) or obj.get("type") != "FeatureCollection":
        raise OgeStatsError(
            "OGE_STATS_BATCH_UNAVAILABLE", "OGE did not return the configured GeoJSON result"
        )
    stats = parse_stats(obj)
    return OgeVerifiedBatchStats(**stats.model_dump(), batch_task_name=batch.task_name)


def parse_stats(payload: Any) -> OgeCandidateStats:
    """Accept the single-unit cloud result, optionally in a standard API envelope."""
    if not isinstance(payload, dict):
        raise OgeStatsError("OGE_STATS_RESULT_INVALID", "OGE did not return a JSON object")
    if "code" in payload and payload["code"] not in (0, 200, 20000, "0", "200", "20000"):
        raise OgeStatsError("OGE_STATS_UPSTREAM_REJECTED", "OGE rejected the statistics request")
    if "features" not in payload and "positive_pixels" not in payload:
        payload = payload.get("data", payload.get("result", payload))
    if isinstance(payload, dict) and payload.get("type") == "FeatureCollection":
        features = payload.get("features")
        if isinstance(features, list) and len(features) == 1 and isinstance(features[0], dict):
            payload = features[0].get("properties")
        else:
            payload = None
    if not isinstance(payload, dict):
        raise OgeStatsError("OGE_STATS_RESULT_INVALID", "OGE did not return one statistic record")
    count = payload.get("positive_pixels")
    area = payload.get("candidate_area_m2")
    if count is None or area is None:
        raise OgeStatsError(
            "OGE_STATS_RESULT_NOT_RETURNED",
            "OGE response did not include the computed statistic fields",
        )
    if (
        payload.get("unit_id") != UNIT_ID
        or type(count) not in (int, float)
        or type(area) not in (int, float)
        or not 0 <= count <= 10_000
        or not 0 <= area <= 1_000_000
        or count != int(count)
        or not math.isclose(area, count * 100, rel_tol=0.0, abs_tol=1e-6)
    ):
        raise OgeStatsError("OGE_STATS_RESULT_INVALID", "OGE statistic metadata is inconsistent")
    return OgeCandidateStats(unit_id=UNIT_ID, positive_pixels=int(count), candidate_area_m2=area)


def fetch_jiangxia_stats(authorization: str | None) -> OgeCandidateStats:
    service_name = os.getenv("OGE_NATIVE_STATS_SERVICE", SERVICE_NAME).strip()
    app_key = os.getenv("OGE_APP_KEY", "").strip()
    if not service_name or not app_key:
        raise OgeStatsError("OGE_STATS_NOT_CONFIGURED", "OGE personal service is not configured", 503)
    auth = authorization or ""
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
        raise OgeStatsError("OGE_STATS_AUTH_REQUIRED", "An OGE Bearer token is required", 401)
    endpoint = f"{OGE_ORIGIN}/api/management/gp-service/process/{quote(service_name, safe='')}/api"
    try:
        response = requests.post(
            endpoint,
            headers={"Authorization": f"Bearer {token}", "appKey": app_key},
            json=SCENES,
            timeout=(10, 240),
            allow_redirects=False,
        )
    except requests.Timeout as error:
        raise OgeStatsError("OGE_STATS_TIMEOUT", "OGE did not respond in time", 504) from error
    except requests.RequestException as error:
        raise OgeStatsError("OGE_STATS_UNREACHABLE", "Could not reach OGE") from error
    if not 200 <= response.status_code < 300:
        raise OgeStatsError(
            "OGE_STATS_UPSTREAM_REJECTED", f"OGE returned HTTP {response.status_code}"
        )
    try:
        payload = response.json()
    except ValueError as error:
        raise OgeStatsError("OGE_STATS_RESULT_INVALID", "OGE did not return JSON") from error
    return parse_stats(payload)
