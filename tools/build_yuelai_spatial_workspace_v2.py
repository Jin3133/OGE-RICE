"""Create the one targeted OGE DAG-node fix without changing any published V1."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
folder = ROOT / "deployment/oge/spatial_workspace"
source = (folder / "yuelai_spatial_workspace_v1.py").read_text()
source = source.split("properties = [", 1)[0]
source += "\n# Distinct Python names and source lines prevent ambiguous repeated SDK nodes.\n"
source += "whole_positive = service.getProcess('Coverage.reduceRegion').execute(positive_only, 'num', 0, aoi, 10.0, 5000000, 'EPSG:32651')\n"
source += "whole_observed = service.getProcess('Coverage.reduceRegion').execute(ndvi, 'num', 0, aoi, 10.0, 5000000, 'EPSG:32651')\n"
for index, key in enumerate(["nw", "ne", "sw", "se"]):
    source += f"geometry_{key} = service.getProcess('Geometry.MultiPolygon').execute(coordinates=PARTITIONS[{index}]['coordinates'], crs='EPSG:32651', geodesic='false')\n"
    source += f"positive_{key} = service.getProcess('Coverage.reduceRegion').execute(positive_only, 'num', 0, geometry_{key}, 10.0, 5000000, 'EPSG:32651')\n"
    source += f"observed_{key} = service.getProcess('Coverage.reduceRegion').execute(ndvi, 'num', 0, geometry_{key}, 10.0, 5000000, 'EPSG:32651')\n"
source += """
result = service.getProcess('Feature.loadFromGeometry').execute(aoi, {
    'workspace_version':'yuelai-spatial-v1', 'coverage_id':coverageID,
    'boundary_version':'yuelai-affine-6gcp-v1', 'analysis_crs':'EPSG:32651',
    'pixel_area_m2':100.0, 'ndvi_threshold':ndviThreshold, 'partition_type':'analysis_grid',
    'count_method':'filtered_non_nodata_num'})
result = service.getProcess('Feature.set').execute(result, [
    'positive_pixels', whole_positive, 'observed_pixels', whole_observed,
    'nw_positive_pixels', positive_nw, 'nw_observed_pixels', observed_nw,
    'ne_positive_pixels', positive_ne, 'ne_observed_pixels', observed_ne,
    'sw_positive_pixels', positive_sw, 'sw_observed_pixels', observed_sw,
    'se_positive_pixels', positive_se, 'se_observed_pixels', observed_se])
stats = service.getProcess('FeatureCollection.createFromFeature').execute(result)
stats.export('HGZ_YUELAI_SPATIAL_COUNTS_V2')
"""
(folder / "yuelai_spatial_workspace_v2.py").write_text(source)
print("Created explicit per-zone SDK nodes; V1 and mask source unchanged")
