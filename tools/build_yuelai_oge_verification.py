"""Generate the OGE entry from the fixed boundary registry and recorded parameters."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path,
        default=ROOT / "deployment/oge/yuelai_native/verification-input.json",
    )
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    registry = json.loads((ROOT / config["boundary_registry"]).read_text(encoding="utf-8"))
    for asset in registry["assets"]:
        actual = hashlib.sha256((ROOT / asset["path"]).read_bytes()).hexdigest()
        if actual != asset["sha256"]:
            raise ValueError(f"fixed asset hash mismatch: {asset['path']}")
    projected = next(a for a in registry["assets"] if a["role"] == "analysis_boundary_utm51n")
    geographic = next(a for a in registry["assets"] if a["role"] == "analysis_boundary_wgs84")
    payload = json.loads((ROOT / projected["path"]).read_text(encoding="utf-8"))
    geometry = payload["features"][0]["geometry"]
    if geometry["type"] != "MultiPolygon" or projected["crs"] != config["analysis_crs"]:
        raise ValueError("boundary type or projection does not match the verification input")
    properties = {
        "unit_id": registry["unit_id"], "unit_name": registry["unit_name"],
        "boundary_version": registry["boundary_version"],
        "boundary_sha256": projected["sha256"],
        "verification_id": config["verification_id"],
        "product_id": config["product_id"], "search_datetime": config["datetime"],
        "cloud_cover_max": config["cloud_cover_max"], "mosaic_method": config["mosaic_method"],
        "analysis_crs": config["analysis_crs"], "scale_metres": config["scale_metres"],
        "ndvi_threshold": config["ndvi_threshold"], "method_scope": config["method_scope"],
    }
    if config.get("coverage_id"):
        properties["coverage_id"] = config["coverage_id"]
        image_source = (
            "image = service.getCoverage(\n"
            f"    coverageID={config['coverage_id']!r}, productID={config['product_id']!r}\n"
            ")\n"
        )
    else:
        image_source = f'''images = service.getCoverageCollection(
    productID={config['product_id']!r},
    datetime={config['datetime']!r},
    bbox=SEARCH_BBOX_WGS84,
    cloudCoverMax={config['cloud_cover_max']!r},
)
image = service.getProcess("CoverageCollection.mosaic").execute(images, method="median")
'''
    pre_clip = config.get("pre_clip", True)
    clip_source = 'image = service.getProcess("Coverage.clip").execute(image, aoi)\n' if pre_clip else ''
    if "pre_clip" in config:
        properties["pre_clip"] = pre_clip
    valid_count = config.get("count_method") == "filtered_non_nodata_num"
    if valid_count:
        properties["count_method"] = config["count_method"]
        properties["pixel_area_m2"] = config["scale_metres"] ** 2
        statistics_source = f'''# Keep only class 1; background 0 must not be included by the num reducer.
positive_only = service.getProcess("Coverage.filter").execute(mask, 1.0, 1.0)
positive = service.getProcess("Coverage.reduceRegion").execute(
    positive_only, "num", 0, aoi, {config['scale_metres']!r}, {config['max_pixels']!r}, {config['analysis_crs']!r}
)
observed_pixels = service.getProcess("Coverage.reduceRegion").execute(
    ndvi, "num", 0, aoi, {config['scale_metres']!r}, {config['max_pixels']!r}, {config['analysis_crs']!r}
)
# Return original-band counts in the same job to distinguish missing data from NDVI issues.
red = service.getProcess("Coverage.selectBands").execute(image, ["B04"])
nir = service.getProcess("Coverage.selectBands").execute(image, ["B08"])
red_pixels = service.getProcess("Coverage.reduceRegion").execute(
    red, "num", 0, aoi, {config['scale_metres']!r}, {config['max_pixels']!r}, {config['analysis_crs']!r}
)
nir_pixels = service.getProcess("Coverage.reduceRegion").execute(
    nir, "num", 0, aoi, {config['scale_metres']!r}, {config['max_pixels']!r}, {config['analysis_crs']!r}
)
'''
        result_fields = '["positive_pixels", positive, "observed_pixels", observed_pixels, "red_valid_pixels", red_pixels, "nir_valid_pixels", nir_pixels]'
    else:
        statistics_source = f'''observed = service.getProcess("Coverage.subtractNum").execute(zero, -1.0)

# Statistics use an explicitly requested 10 m projected analysis grid.
positive = service.getProcess("Coverage.reduceRegion").execute(
    mask, "sum", 0, aoi, {config['scale_metres']!r}, {config['max_pixels']!r}, {config['analysis_crs']!r}
)
area_layer = service.getProcess("Coverage.multiplyNum").execute(mask, {config['scale_metres'] ** 2!r})
area_m2 = service.getProcess("Coverage.reduceRegion").execute(
    area_layer, "sum", 0, aoi, {config['scale_metres']!r}, {config['max_pixels']!r}, {config['analysis_crs']!r}
)
observed_pixels = service.getProcess("Coverage.reduceRegion").execute(
    observed, "sum", 0, aoi, {config['scale_metres']!r}, {config['max_pixels']!r}, {config['analysis_crs']!r}
)
'''
        result_fields = '["positive_pixels", positive, "candidate_area_m2", area_m2,\n             "observed_pixels", observed_pixels]'
    title = config.get("script_title") or ("Yuelai filtered-positive and valid-pixel count v4." if valid_count else "Yuelai embedded-boundary imagery and area verification v1.")
    script = f'''"""{title}

Generated by tools/build_yuelai_oge_verification.py; edit its input configuration instead.
Boundary source: {projected['path']}
Boundary SHA256: {projected['sha256']}
Official script-training slides 14/15: collection, median mosaic, coordinate geometry.
Area operators and feature export follow the successful Jiangxia V6 implementation.
"""

import oge


BOUNDARY_COORDINATES = {geometry['coordinates']!r}
SEARCH_BBOX_WGS84 = {geographic['bbox']!r}

oge.initialize()
service = oge.Service()

aoi = service.getProcess("Geometry.MultiPolygon").execute(
    coordinates=BOUNDARY_COORDINATES,
    crs={config['analysis_crs']!r},
    geodesic="false",
)
{image_source}{clip_source}image = service.getProcess("Coverage.toFloat").execute(image)
ndvi = service.getProcess("Coverage.normalizedDifference").execute(image, ["B08", "B04"])
zero = service.getProcess("Coverage.multiplyNum").execute(ndvi, 0.0)
threshold = service.getProcess("Coverage.subtractNum").execute(zero, {-config['ndvi_threshold']!r})
mask = service.getProcess("Coverage.gt").execute(ndvi, threshold)
{statistics_source}result = service.getProcess("Feature.loadFromGeometry").execute(aoi, {properties!r})
result = service.getProcess("Feature.set").execute(
    result, {result_fields}
)
stats = service.getProcess("FeatureCollection.createFromFeature").execute(result)
stats.export({config['export_name']!r})
'''
    if config.get("single_line_statements", False):
        # The native OGE editor auto-indents pasted multiline calls.
        script = ast.unparse(ast.parse(script)) + "\n"
    ast.parse(script)
    target = ROOT / config["output_script"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(script, encoding="utf-8")
    print(json.dumps({"script": str(target), "bytes": target.stat().st_size,
                      "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                      "boundary_version": registry["boundary_version"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
