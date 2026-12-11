"""Validate OGE-normalized counts and write the Web workspace manifest.

Raster counts and the disjoint-region complement are computed exclusively in
OGE. This tool validates structured results, joins frozen vector geometries and
registers an unchanged platform GeoTIFF cache for map display.
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from oge_main.infrastructure.oge_auth import load_server_credentials
from oge_main.infrastructure.oge_live_run import _request, _result_records, _unwrap

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/quality/yuelai_spatial_workspace_2026-12-10"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def main():
    credentials = load_server_credentials()

    def call(url, **kwargs):
        return _unwrap(_request("GET", url, credentials, **kwargs), credentials)

    origin = "https://openge.org.cn"
    states = {
        kind: json.loads((ROOT / "data/catalog" / filename).read_text())
        for kind, filename in [
            ("normalization", "yuelai_stats_normalize_execution_2026-12-10.json"),
            ("mask", "yuelai_mask_execution_2026-12-10.json"),
            ("raster_statistics", "yuelai_spatial_workspace_v2_execution_2026-12-10.json"),
        ]
    }
    rows = {}
    for kind in ["normalization", "mask"]:
        state = states[kind]
        data = call(origin + "/api/computation-api/process/" + state["process_id"])
        matches = [r for r in _result_records(data) if r.get("recordId") == state["process_id"]]
        if len(matches) != 1:
            raise ValueError("Expected one result record")
        row = matches[0]
        write(
            OUT / (kind + "-final-status.json"),
            {
                key: row.get(key)
                for key in [
                    "id",
                    "recordId",
                    "algorithmName",
                    "algorithmResultName",
                    "resultStatus",
                    "resultFileStatus",
                    "message",
                    "metaInfo",
                    "bandStats",
                ]
            },
        )
        if str(row.get("resultStatus")) == "2":
            raise ValueError(kind + " failed: " + str(row.get("message")))
        if str(row.get("resultFileStatus")) != "1":
            raise ValueError(kind + " output is not complete")
        rows[kind] = row
    raw = call(
        origin + "/api/asset/algorithm-processing-result/download",
        params={"id": rows["normalization"]["id"]},
    )
    write(OUT / "normalized-cloud-counts.geojson", raw)
    props = raw["features"][0]["properties"]
    if props["normalization_version"] != "yuelai-disjoint-complement-v1":
        raise ValueError("Unknown normalization method")
    if props["raster_source_process_id"] != states["raster_statistics"]["process_id"]:
        raise ValueError("Raster provenance differs")
    normalized = json.loads(base64.b64decode(props["units_base64"], validate=True).decode("utf-8"))
    indexed = {row["unit_id"]: row for row in normalized}
    features = json.loads(
        (ROOT / "deployment/oge/spatial_workspace/units-wgs84.geojson").read_text()
    )["features"]
    if len(indexed) != 4 or set(indexed) != {f["properties"]["unit_id"] for f in features}:
        raise ValueError("Partition identities differ")
    for feature in features:
        prop = feature["properties"]
        prop.pop("key", None)
        row = indexed[prop["unit_id"]]
        for field in ["positive_pixels", "observed_pixels"]:
            value = row[field]
            if type(value) not in (int, float) or not float(value).is_integer() or value < 0:
                raise ValueError("Invalid cloud-normalized count")
            prop[field] = int(value)
        if (
            not 0 <= prop["positive_pixels"] <= prop["observed_pixels"]
            or prop["observed_pixels"] == 0
        ):
            raise ValueError("Invalid observation bounds")
        prop.update(
            pixel_area_m2=100.0,
            source_process_id=states["normalization"]["process_id"],
            raster_source_process_id=states["raster_statistics"]["process_id"],
            count_method=row["count_method"],
        )
    totals = {
        field: sum(f["properties"][field] for f in features)
        for field in ["positive_pixels", "observed_pixels"]
    }
    for field, value in totals.items():
        if value != props[field]:
            raise ValueError("Partition totals differ from cloud AOI total")
    if props["coverage_id"] != "T51SUR_20250825T023611":
        raise ValueError("Wrong source image")
    original = json.loads(
        (
            ROOT / "data/boundaries/yuelai/v1/hgz_yuelai_analysis_boundary_v1_wgs84.geojson"
        ).read_text()
    )
    vertices = []

    def walk(value):
        if isinstance(value, list) and value and isinstance(value[0], (int, float)):
            vertices.append(value)
        elif isinstance(value, list):
            for part in value:
                walk(part)

    walk(original["features"][0]["geometry"]["coordinates"])
    extent = [
        min(p[0] for p in vertices),
        min(p[1] for p in vertices),
        max(p[0] for p in vertices),
        max(p[1] for p in vertices),
    ]
    cache = json.loads((OUT / "mask-cache.json").read_text())
    cachepath = ROOT / cache["local_path"]
    if hashlib.sha256(cachepath.read_bytes()).hexdigest() != cache["source_sha256"]:
        raise ValueError("Mask cache differs from platform original")
    manifest = {
        "manifest_version": "yuelai-spatial-v1",
        "recorded_at": datetime.now(UTC).isoformat(),
        "source_process_id": states["normalization"]["process_id"],
        "service_name": states["normalization"]["service_name"],
        "raster_source_process_id": states["raster_statistics"]["process_id"],
        "raster_service_name": states["raster_statistics"]["service_name"],
        "coverage_id": props["coverage_id"],
        "analysis_date": "2025-08-25",
        "analysis_year": 2025,
        "boundary_version": "yuelai-affine-6gcp-v1",
        "ndvi_threshold": 0.25,
        "analysis_crs": "EPSG:32651",
        "pixel_area_m2": 100.0,
        "partition_type": "analysis_grid",
        "unit_count": 4,
        "totals": totals,
        "partition_counts_equal_full_aoi": True,
        "historical_positive_count_matches": totals["positive_pixels"] == 748190,
        "historical_observed_count_matches": totals["observed_pixels"] == 1001478,
        "units": {"type": "FeatureCollection", "features": features},
        "mask": {
            "record_id": rows["mask"]["id"],
            "source_process_id": states["mask"]["process_id"],
            "service_name": states["mask"]["service_name"],
            "media_type": "image/tiff",
            "url": "/api/v1/spatial-workspace/mask.tif",
            "local_path": cache["local_path"],
            "source_sha256": cache["source_sha256"],
            "extent_wgs84": extent,
            "nodata": -128,
            "size_bytes": 2625536,
            "width": 1280,
            "height": 2048,
            "source_coverage_id": props["coverage_id"],
            "ndvi_threshold": 0.25,
            "boundary_version": "yuelai-affine-6gcp-v1",
        },
        "statistics_record_id": rows["normalization"]["id"],
        "raster_statistics_record_id": 18305,
        "normalization_version": props["normalization_version"],
        "local_raster_statistics": False,
        "raster_cloud_submissions": 3,
        "normalization_cloud_submissions": 1,
    }
    path = ROOT / "data/catalog/yuelai_spatial_workspace_manifest.json"
    write(path, manifest)
    print(
        json.dumps(
            {
                "manifest": str(path.relative_to(ROOT)),
                "totals": totals,
                "unit_counts": [
                    {
                        k: f["properties"][k]
                        for k in ["unit_id", "positive_pixels", "observed_pixels", "count_method"]
                    }
                    for f in features
                ],
                "mask_record_id": rows["mask"]["id"],
                "source_process_id": manifest["source_process_id"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
