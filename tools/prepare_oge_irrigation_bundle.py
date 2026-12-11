"""Package existing irrigation assets for OGE; perform no model or area calculation."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import rasterio
from rasterio.warp import transform_geom


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-project", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source_project.resolve()
    output = args.output.resolve()
    if output.exists():
        raise ValueError("output must be a new directory; existing bundles are preserved")

    fit_path = source / "data/derived/georeferencing/yuelai/business-draft-fit-response.json"
    boundary_path = source / "data/derived/business-cycle/yuelai-v1/management-unit.geojson"
    rgb_path = source / "outputs/model-runs/yuelai-deeplabv3plus-adapted-v1/source-rgb.tif"
    label_path = source / "data/derived/business-cycle/yuelai-v1/candidate-mask.tif"
    valid_path = source / "data/derived/business-cycle/yuelai-v1/valid-observation-mask.tif"
    quota_path = source / "data/reference/agronomy/haimen-rice-v1.json"
    run_path = source / "outputs/model-runs/yuelai-deeplabv3plus-adapted-v1/model-run.json"
    fit = read_json(fit_path)
    original_boundary = read_json(boundary_path)
    geometry = original_boundary["features"][0]["geometry"]
    if geometry != fit["boundary"]["geometry"]:
        raise ValueError("boundary does not match the selected georeferencing fit")
    if fit["report"]["control_point_count"] != 6:
        raise ValueError("expected the recorded six-point business georeferencing version")

    raster_metadata = {}
    for role, path in [("rgb_reference", rgb_path), ("historical_annotation", label_path),
                       ("valid_footprint", valid_path)]:
        with rasterio.open(path) as dataset:
            raster_metadata[role] = {
                "crs": str(dataset.crs), "width": dataset.width, "height": dataset.height,
                "bands": dataset.count, "dtypes": list(dataset.dtypes),
                "transform": list(dataset.transform)[:6],
            }
    rgb_metadata = raster_metadata["rgb_reference"]
    east = fit["report"]["coefficients_easting"]
    north = fit["report"]["coefficients_northing"]
    expected_transform = [east[1], east[2], east[0], north[1], north[2], north[0]]
    for metadata in raster_metadata.values():
        if (metadata["crs"] != fit["report"]["projected_crs"]
                or metadata["width"] != fit["image_width"]
                or metadata["height"] != fit["image_height"]
                or any(abs(a - b) > 1e-8 for a, b in zip(
                    metadata["transform"], expected_transform, strict=True))):
            raise ValueError("raster grid does not match the recorded business fit")
    if rgb_metadata["bands"] != 3:
        raise ValueError("expected the existing three-band RGB reference")

    output.mkdir(parents=True)
    properties = {
        "unit_id": "HGZ_YUELAI", "name": "悦来灌区", "province": "江苏省",
        "city": "南通市", "district": "海门区", "administrative_code": "320614",
        "boundary_source": "georeferenced_image_footprint",
        "boundary_version": "yuelai-affine-6gcp-v1", "official_service_boundary": False,
        "source_acquisition_date": None,
        "fit_rmse_m": fit["report"]["rmse_metres"],
    }
    assets = []

    def register(relative: str, role: str, original: Path | None = None,
                 spatial: bool = False) -> None:
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if original is not None:
            shutil.copy2(original, target)
            if digest(original) != digest(target):
                raise ValueError(f"copy integrity check failed: {relative}")
        assets.append({
            "role": role, "file": relative, "source_path": str(original) if original else str(boundary_path),
            "bytes": target.stat().st_size, "sha256": digest(target),
            "proposed_oge_reference": f"myData/{target.name}" if spatial else None,
            "oge_resource_id": None, "platform_status": "prepared_locally",
            "raster_metadata": raster_metadata.get(role),
        })

    for suffix, crs in [("wgs84", "EPSG:4326"), ("utm51n", "EPSG:32651")]:
        relative = f"10_boundaries/hgz_yuelai_analysis_boundary_v1_{suffix}.geojson"
        projected = geometry if crs == "EPSG:4326" else transform_geom("EPSG:4326", crs, geometry)
        collection = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": properties, "geometry": projected}]}
        if crs != "EPSG:4326":
            collection["crs"] = {"type": "name", "properties": {"name": crs}}
        write_json(output / relative, collection)
        register(relative, f"analysis_boundary_{suffix}", spatial=True)

    for relative, role, path, spatial in [
        ("20_reference/hgz_yuelai_annotation_v1.tif", "historical_annotation", label_path, True),
        ("20_reference/hgz_yuelai_valid_footprint_v1.tif", "valid_footprint", valid_path, True),
        ("30_imagery/hgz_yuelai_rgb_v1.tif", "rgb_reference", rgb_path, True),
        ("00_catalog/georeferencing-fit.json", "georeferencing_fit", fit_path, False),
        ("00_catalog/haimen-rice-parameters.json", "agronomy_reference", quota_path, False),
        ("00_catalog/prior-local-model-run.json", "historical_model_provenance", run_path, False),
    ]:
        register(relative, role, path, spatial)

    manifest = {
        "bundle_id": "hgz-yuelai-oge-input-v1", "prepared_at": datetime.now(timezone.utc).isoformat(),
        "unit": properties, "assets": assets,
        "platform_status": "not_uploaded", "new_cloud_jobs": [],
        "sensing_date": None,
        "reference_grid": rgb_metadata,
        "workflow": {
            "analysis_scope": "Use the existing Yuelai boundary; subdivision is for computation only.",
            "platform_imagery": "Search OGE imagery intersecting Yuelai; select new coverage IDs.",
            "processing": "Run imagery extraction, area statistics and demand calculations in OGE.",
            "historical_assets": "RGB, labels and old model run are reference inputs, not a new cloud result.",
        },
    }
    write_json(output / "00_catalog/asset-manifest.json", manifest)
    with (output / "00_catalog/upload-index.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["role", "file", "bytes", "sha256",
                                                   "proposed_oge_reference", "platform_status"])
        writer.writeheader()
        writer.writerows({key: asset[key] for key in writer.fieldnames} for asset in assets)
    (output / "README.md").write_text(
        "# 悦来灌区 OGE 接入包\n\n"
        "本包复用已保存的六点配准成果，整理已有文件，不执行推理或面积、需水计算。\n\n"
        "## 平台上传顺序\n\n"
        "1. 先上传 10_boundaries 中 WGS84 GeoJSON 至个人矢量数据，核对实际资源名与 ID。\n"
        "2. 用悦来范围检索平台影像，重新登记产品、日期及 coverageID；江夏影像不覆盖该灌区。\n"
        "3. 需要引用自有高分影像时，上传 30_imagery 中 RGB GeoTIFF 至个人栅格数据。\n"
        "4. 20_reference 中人工标签和有效覆盖掩膜用于参考与质量比较，按需上传。\n"
        "5. 每次上传后在独立资源登记表记录实际资源引用；本包保留为准备阶段快照。\n\n"
        "## 资料口径\n\n"
        "业务范围来自悦来裁切影像的配准轮廓。影像采集年份尚无原始记录，不从业务 ID 推断。\n"
        "RGB 与标签均来自原有资料；新选平台影像需登记自身日期，与历史标签对照时核对时期。\n"
        "UTM 边界和已有栅格采用 EPSG:32651；WGS84 文件用于检索与通用交换。\n"
        "已有定额文件记录海门区域整季参数，任务按实际选择的定额口径计算。\n\n"
        "## 官方依据\n\n"
        "官方脚本培训 PPT 第 8、15 页介绍个人资源上传及 myData 引用；第 14 页介绍影像集合检索。\n"
        "manifest 中 myData 路径是上传命名建议，尚未获得平台资源 ID。\n",
        encoding="utf-8",
    )
    print(json.dumps({"bundle": str(output), "assets": len(assets),
                      "asset_bytes": sum(item["bytes"] for item in assets),
                      "status": manifest["platform_status"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
