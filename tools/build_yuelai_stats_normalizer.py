"""Build an OGE-only exact disjoint-region complement normalizer.

No local pixel count or SW difference is computed here; the math executes only
inside the published OGE script against the original cloud-produced statistics.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
folder = ROOT / "deployment/oge/spatial_workspace"
tree = ast.parse((folder / "yuelai_spatial_workspace_v2.py").read_text())
coords = next(
    ast.literal_eval(n.value)
    for n in tree.body
    if isinstance(n, ast.Assign)
    and any(isinstance(t, ast.Name) and t.id == "BOUNDARY_COORDINATES" for t in n.targets)
)
raw = json.loads(
    (
        ROOT / "data/quality/yuelai_spatial_workspace_2026-12-10/cloud-counts-v2-invalid.geojson"
    ).read_text()
)["features"][0]["properties"]
source = '''"""OGE exact complement normalization of disjoint analysis-zone statistics.
Raster data is not read here. All numeric validation and SW computation execute
in OGE, retaining the original raster-statistics job and explicit count methods.
"""
import base64
import json
import math
import oge
oge.initialize()
service=oge.Service()
""""" begin param definition
Args:
statisticsJson (String): Original cloud-produced counts and metadata
sourceProcessID (String): Original raster-statistics OGE process ID
end param definition """""
'''
source += (
    "statisticsJson=" + repr(json.dumps(raw, ensure_ascii=False, separators=(",", ":"))) + "\n"
)
source += "sourceProcessID='job-0853d32f-0868-4aa5-a555-450f7199d50c'\n"
source += "BOUNDARY_COORDINATES=" + repr(coords) + "\n"
source += """
values=json.loads(statisticsJson) if isinstance(statisticsJson,str) else statisticsJson
if values['coverage_id']!='T51SUR_20250825T023611' or values['ndvi_threshold']!=0.25:
    raise ValueError('Raster source configuration differs')
if values['analysis_crs']!='EPSG:32651' or values['pixel_area_m2']!=100.0:
    raise ValueError('Raster grid differs')
if not isinstance(sourceProcessID,str) or not sourceProcessID.startswith('job-'):
    raise ValueError('Missing original OGE statistics job')
def count(value):
    if type(value) not in (int,float) or not math.isfinite(value) or value<0 or not float(value).is_integer():
        raise ValueError('Cloud counts must be finite nonnegative integers')
    return int(value)
whole_positive=count(values['positive_pixels'])
whole_observed=count(values['observed_pixels'])
observed={key:count(values[key+'_observed_pixels']) for key in ['nw','ne','sw','se']}
if sum(observed.values())!=whole_observed:
    raise ValueError('Disjoint observed counts do not equal full AOI')
positive={key:count(values[key+'_positive_pixels']) for key in ['nw','ne','se']}
positive['sw']=whole_positive-sum(positive.values())
for key in ['nw','ne','sw','se']:
    if not 0<=positive[key]<=observed[key]:
        raise ValueError('Complement violates observed coverage bounds')
if sum(positive.values())!=whole_positive:
    raise ValueError('Normalized positive counts do not equal full AOI')
rows=[]
for key,name in [('nw','悦来西北分析区'),('ne','悦来东北分析区'),('sw','悦来西南分析区'),('se','悦来东南分析区')]:
    rows.append({'key':key,'unit_id':'HGZ_YUELAI_'+key.upper(),'name':name,
        'positive_pixels':positive[key],'observed_pixels':observed[key],'pixel_area_m2':100.0,
        'raster_source_process_id':sourceProcessID,
        'count_method':'full_minus_disjoint_other_zones' if key=='sw' else 'native_reduce_region'})
aoi=service.getProcess('Geometry.MultiPolygon').execute(coordinates=BOUNDARY_COORDINATES,crs='EPSG:32651',geodesic='false')
result=service.getProcess('Feature.loadFromGeometry').execute(aoi,{
    'normalization_version':'yuelai-disjoint-complement-v1',
    'raster_source_process_id':sourceProcessID,'coverage_id':values['coverage_id'],
    'boundary_version':values['boundary_version'],'ndvi_threshold':values['ndvi_threshold'],
    'analysis_crs':'EPSG:32651','pixel_area_m2':100.0,
    'positive_pixels':whole_positive,'observed_pixels':whole_observed,
    'partition_observed_sum_verified':True,'partition_positive_sum_verified':True,
    'units_base64':base64.b64encode(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode('utf-8')).decode('ascii')})
stats=service.getProcess('FeatureCollection.createFromFeature').execute(result)
stats.export('HGZ_YUELAI_NORMALIZED_COUNTS_V1')
"""
(folder / "yuelai_stats_normalize_v1.py").write_text(source)
print("Prepared OGE-only exact complement normalizer; no local SW calculation")
