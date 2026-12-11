"""Publish/submit/reconcile the fixed multi-output OGE spatial workspace once."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

from oge_main.infrastructure.oge_auth import load_server_credentials
from oge_main.infrastructure.oge_live_run import _request, _result_records, _unwrap

ROOT = Path(__file__).resolve().parents[1]
NAME = "yuelai_spatial_workspace_v1"
SOURCE = ROOT / "deployment/oge/spatial_workspace" / f"{NAME}.py"
STATE = ROOT / "data/catalog/yuelai_spatial_workspace_execution_2026-12-10.json"
OUT = ROOT / "data/quality/yuelai_spatial_workspace_2026-12-10"
BASE = "https://openge.org.cn/api/management/gp-service"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def defs(value):
    if value is None:
        return []
    value = json.loads(value) if isinstance(value, str) else value
    if not isinstance(value, list):
        raise TypeError("Expected definition list")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["publish", "submit", "poll"])
    parser.add_argument("--kind", choices=["stats", "stats2", "mask", "normalize"], default="stats")
    args = parser.parse_args()
    global NAME, SOURCE, STATE, OUT
    if args.kind == "mask":
        NAME = "yuelai_mask_v1"
        SOURCE = ROOT / "deployment/oge/spatial_workspace" / f"{NAME}.py"
        STATE = ROOT / "data/catalog/yuelai_mask_execution_2026-12-10.json"
        OUT = ROOT / "data/quality/yuelai_spatial_workspace_2026-12-10/mask"
    if args.kind == "stats2":
        NAME = "yuelai_spatial_workspace_v2"
        SOURCE = ROOT / "deployment/oge/spatial_workspace" / f"{NAME}.py"
        STATE = ROOT / "data/catalog/yuelai_spatial_workspace_v2_execution_2026-12-10.json"
        OUT = ROOT / "data/quality/yuelai_spatial_workspace_2026-12-10/stats-v2"
    if args.kind == "normalize":
        NAME = "yuelai_stats_normalize_v1"
        SOURCE = ROOT / "deployment/oge/spatial_workspace" / f"{NAME}.py"
        STATE = ROOT / "data/catalog/yuelai_stats_normalize_execution_2026-12-10.json"
        OUT = ROOT / "data/quality/yuelai_spatial_workspace_2026-12-10/normalize"
    cred = load_server_credentials()

    def call(method, url, **kw):
        return _unwrap(_request(method, url, cred, **kw), cred)

    source = SOURCE.read_text()
    source_hash = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    publication = ROOT / "data/catalog" / f"{NAME}_publication_2026-12-10.json"
    if args.action == "publish":
        page = call(
            "GET",
            BASE + "/page",
            params={
                "pageNumber": 1,
                "pageSize": 20,
                "serviceScope": "personal",
                "searchName": NAME,
            },
        )
        items = (
            page
            if isinstance(page, list)
            else next(page[k] for k in ["records", "rows", "list"] if k in page)
        )
        item = next((r for r in items if r.get("serviceName") == NAME), None)
        created = False
        if item is None:
            analyzed = call("POST", BASE + "/analyzeScript", json={"sourceCode": source})
            write(OUT / "analyzed-definitions.json", analyzed)
            outputs = defs(analyzed["outputDefinition"])
            if len(outputs) != 1:
                raise ValueError("Expected one declared output")
            fixed = []
            for d in outputs:
                fixed.append(
                    {**d, "dataType": "Coverage" if "MASK" in d["name"] else "FeatureCollection"}
                )
            payload = {
                "serviceName": NAME,
                "description": "悦来四分析分区云端像元统计与裁剪种植掩膜，输出GeoJSON和GeoTIFF，10米网格。",
                "serviceScope": "personal",
                "sourceType": "script",
                "sourceCode": source,
                "params": json.dumps(defs(analyzed["params"]), ensure_ascii=False),
                "inputDefinition": json.dumps(
                    defs(analyzed["inputDefinition"]), ensure_ascii=False
                ),
                "outputDefinition": json.dumps(fixed, ensure_ascii=False),
            }
            call("POST", BASE + "/publish", json=payload)
            created = True
            page = call(
                "GET",
                BASE + "/page",
                params={
                    "pageNumber": 1,
                    "pageSize": 20,
                    "serviceScope": "personal",
                    "searchName": NAME,
                },
            )
            items = (
                page
                if isinstance(page, list)
                else next(page[k] for k in ["records", "rows", "list"] if k in page)
            )
            item = next(r for r in items if r.get("serviceName") == NAME)
        detail = call("GET", BASE + "/" + quote(item["uuid"], safe="") + "/" + NAME)
        if detail["sourceCode"].strip() != source.strip():
            raise ValueError("Existing source differs; not overwritten")
        write(
            publication,
            {
                "date": "2026-12-10",
                "service_name": NAME,
                "service_uuid": item["uuid"],
                "service_id": item["id"],
                "source_file": str(SOURCE.relative_to(ROOT)),
                "source_sha256": source_hash,
                "readback_source_matches": True,
                "output_definition": defs(detail["outputDefinition"]),
                "created_this_call": created,
                "raster_jobs_submitted": 0,
            },
        )
        print(
            json.dumps(
                {
                    "published": True,
                    "service": NAME,
                    "output_definition": defs(detail["outputDefinition"]),
                }
            )
        )
        return
    state = json.loads(STATE.read_text()) if STATE.exists() else None
    if args.action == "submit" and state is None:
        pub = json.loads(publication.read_text())
        assert pub["source_sha256"] == source_hash
        state = {
            "date": "2026-12-10",
            "service_name": NAME,
            "source_sha256": source_hash,
            "status": "submission_started",
            "parameters": {"coverageID": "T51SUR_20250825T023611", "ndviThreshold": 0.25},
            "submission_attempts": 1,
        }
        if args.kind == "normalize":
            raw = json.loads(
                (
                    ROOT
                    / "data/quality/yuelai_spatial_workspace_2026-12-10/cloud-counts-v2-invalid.geojson"
                ).read_text()
            )
            state["parameters"] = {
                "statisticsJson": json.dumps(
                    raw["features"][0]["properties"], ensure_ascii=False, separators=(",", ":")
                ),
                "sourceProcessID": "job-0853d32f-0868-4aa5-a555-450f7199d50c",
            }
            state["raster_jobs_submitted"] = 0
        write(STATE, state)
        try:
            data = call("POST", BASE + "/process/" + NAME + "/api", json=state["parameters"])
        except Exception as exc:
            state.update(
                status="submission_needs_review",
                error_code=getattr(exc, "code", type(exc).__name__),
                error_message=str(exc),
            )
            write(STATE, state)
            raise
        write(OUT / "submission-response.json", data)
        state.update(status="running", process_id=data.get("processId"))
        write(STATE, state)
    if not state or not state.get("process_id"):
        raise ValueError("No saved job ID; no duplicate submission made")
    job = state["process_id"]
    data = call("GET", "https://openge.org.cn/api/computation-api/process/" + job)
    rows = list(_result_records(data))
    summary = []
    for row in rows:
        summary.append(
            {
                k: row.get(k)
                for k in [
                    "id",
                    "recordId",
                    "algorithmName",
                    "algorithmResultName",
                    "resultStatus",
                    "resultFileStatus",
                    "message",
                    "metaInfo",
                    "bandStats",
                    "vectorTms",
                ]
                if k in row
            }
        )
    write(OUT / "process-status.json", summary)
    print(
        json.dumps(
            {
                "status": state["status"],
                "process_id": job,
                "results": [
                    {
                        k: r.get(k)
                        for k in [
                            "id",
                            "algorithmResultName",
                            "resultStatus",
                            "resultFileStatus",
                            "message",
                        ]
                    }
                    for r in summary
                ],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
