"""Build four aligned analysis geometries and an OGE-native multi-output script.

Only vector geometry is prepared locally. Raster reading, classification and all
pixel statistics remain inside OGE.
"""

from __future__ import annotations

import json
from pathlib import Path

from rasterio.warp import transform_geom
from shapely.geometry import MultiPolygon, box, mapping, shape

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "deployment/oge/spatial_workspace"


def main():
    path = ROOT / "data/boundaries/yuelai/v1/hgz_yuelai_analysis_boundary_v1_utm51n.geojson"
    original = json.loads(path.read_text())["features"][0]["geometry"]
    area = shape(original)
    minx, miny, maxx, maxy = area.bounds
    midx = round(((minx + maxx) / 2) / 10) * 10
    midy = round(((miny + maxy) / 2) / 10) * 10
    quadrants = [
        ("nw", "悦来西北分析区", (minx, midy, midx, maxy)),
        ("ne", "悦来东北分析区", (midx, midy, maxx, maxy)),
        ("sw", "悦来西南分析区", (minx, miny, midx, midy)),
        ("se", "悦来东南分析区", (midx, miny, maxx, midy)),
    ]
    projected = []
    features = []
    for key, name, bounds in quadrants:
        part = area.intersection(box(*bounds))
        if part.geom_type == "Polygon":
            part = MultiPolygon([part])
        if part.is_empty or not part.is_valid:
            raise ValueError("Invalid analysis partition")
        geometry = json.loads(json.dumps(mapping(part)))
        projected.append(
            {
                "key": key,
                "unit_id": "HGZ_YUELAI_" + key.upper(),
                "name": name,
                "coordinates": geometry["coordinates"],
            }
        )
        features.append(
            {
                "type": "Feature",
                "id": "HGZ_YUELAI_" + key.upper(),
                "geometry": transform_geom("EPSG:32651", "EPSG:4326", geometry),
                "properties": {
                    "key": key,
                    "unit_id": "HGZ_YUELAI_" + key.upper(),
                    "name": name,
                    "unit_type": "analysis_grid",
                },
            }
        )
    assert (
        abs(
            sum(
                shape({"type": "MultiPolygon", "coordinates": u["coordinates"]}).area
                for u in projected
            )
            - area.area
        )
        < 0.01
    )
    DEST.mkdir(exist_ok=True, parents=True)
    (DEST / "units-wgs84.geojson").write_text(
        json.dumps(
            {"type": "FeatureCollection", "features": features}, ensure_ascii=False, indent=2
        )
        + "\n"
    )
    source = '''"""OGE-native Yuelai four analysis zones plus clipped planting mask.
Vector quadrants are precomputed from the fixed AOI, aligned to the 10 m grid.
All image operations and pixel counts execute in OGE. Old services are retained.
"""
import oge
oge.initialize()
service = oge.Service()

""""" begin param definition
Args:
coverageID (String): Verified full-coverage Sentinel-2 L2A image
ndviThreshold (Double): Planting-mask NDVI threshold
end param definition """""
coverageID = 'T51SUR_20250825T023611'
ndviThreshold = 0.25
'''
    source += (
        "\nBOUNDARY_COORDINATES = "
        + repr(original["coordinates"])
        + "\nPARTITIONS = "
        + repr(projected)
        + "\n"
    )
    source += """
aoi = service.getProcess('Geometry.MultiPolygon').execute(coordinates=BOUNDARY_COORDINATES, crs='EPSG:32651', geodesic='false')
image = service.getCoverage(coverageID=coverageID, productID='S2_MSIL2A')
image = service.getProcess('Coverage.toFloat').execute(image)
ndvi = service.getProcess('Coverage.normalizedDifference').execute(image, ['B08', 'B04'])
zero = service.getProcess('Coverage.multiplyNum').execute(ndvi, 0.0)
threshold = service.getProcess('Coverage.subtractNum').execute(zero, -ndviThreshold)
mask = service.getProcess('Coverage.gt').execute(ndvi, threshold)
positive_only = service.getProcess('Coverage.filter').execute(mask, 1.0, 1.0)
properties = ['positive_pixels', service.getProcess('Coverage.reduceRegion').execute(positive_only, 'num', 0, aoi, 10.0, 5000000, 'EPSG:32651'),
              'observed_pixels', service.getProcess('Coverage.reduceRegion').execute(ndvi, 'num', 0, aoi, 10.0, 5000000, 'EPSG:32651')]
for unit in PARTITIONS:
    geometry = service.getProcess('Geometry.MultiPolygon').execute(coordinates=unit['coordinates'], crs='EPSG:32651', geodesic='false')
    positive = service.getProcess('Coverage.reduceRegion').execute(positive_only, 'num', 0, geometry, 10.0, 5000000, 'EPSG:32651')
    observed = service.getProcess('Coverage.reduceRegion').execute(ndvi, 'num', 0, geometry, 10.0, 5000000, 'EPSG:32651')
    properties.extend([unit['key']+'_positive_pixels', positive, unit['key']+'_observed_pixels', observed])
result = service.getProcess('Feature.loadFromGeometry').execute(aoi, {
    'workspace_version':'yuelai-spatial-v1', 'coverage_id':coverageID,
    'boundary_version':'yuelai-affine-6gcp-v1', 'analysis_crs':'EPSG:32651',
    'pixel_area_m2':100.0, 'ndvi_threshold':ndviThreshold, 'partition_type':'analysis_grid',
    'count_method':'filtered_non_nodata_num'})
result = service.getProcess('Feature.set').execute(result, properties)
stats = service.getProcess('FeatureCollection.createFromFeature').execute(result)
stats.export('HGZ_YUELAI_SPATIAL_COUNTS_V1')
"""
    (DEST / "yuelai_spatial_workspace_v1.py").write_text(source)
    mask_source = source[: source.index("properties = [")]
    mask_source = (
        mask_source[: mask_source.index("PARTITIONS = ")]
        + mask_source[mask_source.index("aoi = ") :]
    )
    mask_source += "clipped_mask = service.getProcess('Coverage.clip').execute(positive_only, aoi)\nclipped_mask.export('HGZ_YUELAI_PLANTING_MASK_V1')\n"
    (DEST / "yuelai_mask_v1.py").write_text(mask_source)
    (DEST / "build-metadata.json").write_text(
        json.dumps(
            {
                "geometry_source": str(path.relative_to(ROOT)),
                "partition_type": "analysis_grid",
                "split_utm51n": [midx, midy],
                "grid_scale_m": 10,
                "partition_count": 4,
                "local_raster_operations": 0,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print(
        json.dumps(
            {
                "split_utm51n": [midx, midy],
                "units": len(features),
                "script_bytes": len(source.encode()),
            }
        )
    )


if __name__ == "__main__":
    main()
