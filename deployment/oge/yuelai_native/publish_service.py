"""Publish the Yuelai script as a personal FeatureCollection service; never run it.

Uses the same endpoints and JSON encoding as the current OGE publish dialog.
Credentials stay in the existing private backend configuration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from oge_main.infrastructure.oge_candidate_stats import OGE_ORIGIN
from oge_main.infrastructure.oge_live_run import _request, _unwrap
from oge_main.infrastructure.oge_yuelai import SERVICE_NAME, load_credentials

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).with_name("yuelai_candidate_stats_v5.py")
BASE = f"{OGE_ORIGIN}/api/management/gp-service"


def definition(value):
    # The official publish dialog treats absent definitions as an empty list.
    if value is None:
        return []
    parsed = json.loads(value) if isinstance(value, str) else value
    if not isinstance(parsed, list) or any(not isinstance(item, dict) for item in parsed):
        raise ValueError("OGE returned an unexpected parameter definition")
    return parsed


def rows(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("records", "list", "rows"):
            if isinstance(value.get(key), list):
                return value[key]
    raise ValueError("OGE returned an unexpected service list")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="publish once if this service does not exist")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--service", default=SERVICE_NAME)
    parser.add_argument("--description", default="悦来灌区遥感种植候选范围与有效像元统计，固定边界，返回 GeoJSON。")
    args = parser.parse_args()
    credentials = load_credentials()
    source_path = args.source.resolve()
    service_name = args.service
    source = source_path.read_text(encoding="utf-8")
    prefix = "yuelai" if service_name == SERVICE_NAME else service_name
    stamp = "2026-12-03" if service_name == SERVICE_NAME else datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    destination = ROOT / f"data/catalog/{prefix}_service_publication_{stamp}.json"

    def call(method, path, **kw):
        return _unwrap(_request(method, BASE + path, credentials, **kw), credentials)

    def find():
        items = rows(call("GET", "/page", params={
            "pageNumber": 1, "pageSize": 20, "serviceScope": "personal", "searchName": service_name,
        }))
        return next((item for item in items if item.get("serviceName") == service_name), None)

    existing = find()
    published_now = False
    if existing is None:
        if not args.publish:
            raise SystemExit("Service not yet published; use --publish after reviewing the fixed source")
        analyzed = call("POST", "/analyzeScript", json={"sourceCode": source})
        params = definition(analyzed["params"])
        inputs = definition(analyzed["inputDefinition"])
        outputs = definition(analyzed["outputDefinition"])
        if len(outputs) != 1:
            raise ValueError("Expected exactly one Yuelai statistics output")
        fixed_outputs = [{**item, "dataType": "FeatureCollection"} for item in outputs]
        payload = {
            "serviceName": service_name,
            "description": args.description,
            "serviceScope": "personal", "sourceType": "script", "sourceCode": source,
            "params": json.dumps(params, ensure_ascii=False),
            "inputDefinition": json.dumps(inputs, ensure_ascii=False),
            "outputDefinition": json.dumps(fixed_outputs, ensure_ascii=False),
        }
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Keep the analyzer's original output and the explicit correction separately.
        destination.with_name(f"{prefix}_service_analyzed_definitions_{stamp}.json").write_text(
            json.dumps({"analyzedResponse": analyzed,
                        "params": params, "inputDefinition": inputs, "outputDefinition": outputs,
                        "publishedOutputDefinition": fixed_outputs}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        call("POST", "/publish", json=payload)
        published_now = True
        existing = find()
        if existing is None:
            raise RuntimeError("Publish returned but the service is not visible; do not repeat publication")
    service_uuid = existing["uuid"]
    details = call("GET", f"/{quote(str(service_uuid), safe='')}/{quote(service_name, safe='')}")
    outputs = definition(details["outputDefinition"])
    if len(outputs) != 1 or outputs[0].get("dataType") != "FeatureCollection":
        raise ValueError("Published service does not declare FeatureCollection; no computation was started")
    remote_source = details.get("sourceCode")
    if not isinstance(remote_source, str) or remote_source.strip() != source.strip():
        raise ValueError("Published source differs from the reviewed Yuelai script")
    record = {
        "recorded_at": datetime.now(UTC).isoformat(), "service_name": service_name,
        "service_uuid": service_uuid, "service_id": existing.get("id"),
        "service_scope": "personal", "published_this_call": published_now,
        "source_file": str(source_path.relative_to(ROOT)),
        "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "readback_source_matches": True, "output_definition": outputs,
        "endpoint": f"{BASE}/process/{service_name}/api",
        "cloud_compute_submissions": 0,
    }
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"service": service_name, "published": published_now,
                      "output_type": "FeatureCollection", "source_matches": True,
                      "record": str(destination.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
