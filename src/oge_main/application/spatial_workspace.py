"""Assemble cloud-produced spatial results without calculating demand or grades."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any

from oge_main.application.yuelai_assessment import quota_options, resolve_quota
from oge_main.infrastructure.oge_irrigation import IrrigationResult
from oge_main.infrastructure.oge_live_run import PROCESS_ID

ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = ROOT / 'data/catalog/yuelai_spatial_workspace_manifest.json'
VERIFIED_SNAPSHOT_PATH = ROOT / 'data/derived/spatial-workspace/yuelai-v1/verified-workspace.json'


def load_manifest() -> dict[str, Any] | None:
    path = Path(os.getenv('OGE_SPATIAL_MANIFEST_PATH') or MANIFEST_PATH)
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, dict) or not PROCESS_ID.fullmatch(str(payload.get('source_process_id', ''))):
        raise ValueError('分区统计未包含有效 OGE 任务号')
    if not payload.get('service_name') or not payload.get('coverage_id'):
        raise ValueError('分区统计缺少影像或服务来源')
    units = payload.get('units')
    if not isinstance(units, dict) or units.get('type') != 'FeatureCollection':
        raise ValueError('分区统计须包含 GeoJSON 要素集合')
    features = units.get('features')
    if not isinstance(features, list) or not 1 <= len(features) <= 500:
        raise ValueError('分区统计没有可用分析单元')
    seen = set()
    for feature in features:
        props = feature.get('properties', {})
        unit_id = props.get('unit_id')
        positive, observed, pixel = (props.get(k) for k in ('positive_pixels', 'observed_pixels', 'pixel_area_m2'))
        if not isinstance(unit_id, str) or not unit_id or unit_id in seen:
            raise ValueError('分区编号为空或重复')
        seen.add(unit_id)
        if type(positive) is not int or type(observed) is not int or not 0 <= positive <= observed or observed <= 0:
            raise ValueError('分区像元统计不完整')
        if type(pixel) not in (int, float) or not math.isfinite(pixel) or pixel <= 0:
            raise ValueError('分区网格面积无效')
        geometry = feature.get('geometry')
        if not isinstance(geometry, dict) or geometry.get('type') not in {'Polygon', 'MultiPolygon'}:
            raise ValueError('分区几何无效')
    return payload


def manifest_digest(manifest: dict) -> str:
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def business_parameters(manifest: dict, quota_record_id: str) -> dict:
    resolve_quota(quota_record_id)
    units = []
    for feature in manifest['units']['features']:
        props = feature['properties']
        units.append({key: props[key] for key in ('unit_id', 'positive_pixels', 'observed_pixels', 'pixel_area_m2')})
        units[-1].update(source_process_id=manifest['source_process_id'], quota_record_id=quota_record_id)
    return {'unitsJson': json.dumps(units, sort_keys=True, separators=(',', ':')), 'mediumShare': .2, 'highShare': .35}


def mask_view(manifest: dict | None) -> dict:
    mask = dict((manifest or {}).get('mask') or {})
    record_id = mask.get('record_id')
    available = mask.get('available') is not False and (str(record_id or '').isdigit() or bool(mask.get('url') or mask.get('tile_url')))
    view = {'available': available, 'media_type': mask.get('media_type', 'image/tiff'),
            'extent_wgs84': mask.get('extent_wgs84'), 'record_id': record_id}
    if mask.get('local_path'):
        view['asset_path'] = mask['local_path']
        view['sha256'] = mask.get('source_sha256')
    if mask.get('nodata') is not None:
        view['nodata'] = mask['nodata']
    if available:
        if str(record_id or '').isdigit() or mask.get('url'):
            view['url'] = '/api/v1/spatial-workspace/mask'
        if mask.get('tile_url'):
            view['tile_url'] = mask['tile_url']
    return view


def assemble_workspace(manifest: dict, result: IrrigationResult, *, process_id: str, operation_id: str,
                       quota_record_id: str, revision: int, updated_at: str) -> dict:
    expected = {f['properties']['unit_id']: f for f in manifest['units']['features']}
    if len(expected) != len(result.units) or set(expected) != {u.unit_id for u in result.units}:
        raise ValueError('OGE 业务结果与分析单元不一致')
    features = []
    for unit in result.units:
        original = expected[unit.unit_id]
        if (unit.source_process_id != manifest['source_process_id'] or unit.quota_record_id != quota_record_id
                or any(getattr(unit, key) != original['properties'][key] for key in ('positive_pixels', 'observed_pixels', 'pixel_area_m2'))):
            raise ValueError('OGE 业务结果与分区统计来源不一致')
        feature = copy.deepcopy(original)
        feature['id'] = unit.unit_id
        feature['properties'].update(unit.model_dump(mode='json'))
        feature['properties']['name'] = original['properties'].get('name') or unit.unit_id
        features.append(feature)
    features.sort(key=lambda f: (-f['properties']['reference_demand_m3'], f['id']))
    return {
        'status': 'ready', 'message': '悦来分区分析已完成', 'revision': revision,
        'updated_at': updated_at, 'manifest_version': manifest.get('manifest_version', 'yuelai-spatial-v1'),
        'manifest_sha256': manifest_digest(manifest),
        'source_manifest_sha256': manifest.get('selection_source_sha256', manifest_digest(manifest)),
        'selected_unit_ids': [u.unit_id for u in result.units],
        'source': {'process_id': manifest['source_process_id'], **{key: manifest.get(key) for key in ('source_process_id', 'raster_source_process_id', 'raster_service_name', 'normalization_process_id', 'count_method', 'service_name', 'coverage_id', 'analysis_date', 'boundary_version')}},
        'mask': mask_view(manifest), 'units': {'type': 'FeatureCollection', 'features': features},
        'metrics': {'candidate_area_mu': round(sum(u.candidate_area_mu for u in result.units), 6),
                    'reference_demand_m3': result.total_reference_demand_m3,
                    'unit_count': result.unit_count, 'high_count': sum(u.attention_level == 'high' for u in result.units)},
        'quota_record_id': quota_record_id, 'quota_options': [q.model_dump(mode='json') for q in quota_options()],
        'calculation': {'execution_location': 'OGE', 'service_name': 'irrigation_business_v3',
                        'process_id': process_id, 'operation_id': operation_id,
                        'calculation_version': result.calculation_version, 'rules_version': result.rules_version,
                        'medium_share': result.medium_share, 'high_share': result.high_share,
                        'quota_catalog_version': result.quota_catalog_version, 'formula': result.formula},
        'current_operation': None, 'versions': [], 'can_run': True,
    }


def write_verified_snapshot(snapshot: dict) -> None:
    path = VERIFIED_SNAPSHOT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def read_verified_snapshot(manifest: dict | None) -> dict | None:
    if not VERIFIED_SNAPSHOT_PATH.is_file():
        return None
    snapshot = json.loads(VERIFIED_SNAPSHOT_PATH.read_text(encoding='utf-8'))
    if snapshot.get('status') != 'ready' or snapshot.get('calculation', {}).get('execution_location') != 'OGE':
        return None
    if manifest and snapshot.get('source_manifest_sha256', snapshot.get('manifest_sha256')) != manifest_digest(manifest):
        return None
    return snapshot


def select_units(manifest: dict, unit_ids: list[str] | None) -> dict:
    selected = copy.deepcopy(manifest)
    available = {f['properties']['unit_id'] for f in manifest['units']['features']}
    wanted = available if unit_ids is None else set(unit_ids)
    if not wanted or len(wanted) != (len(unit_ids) if unit_ids is not None else len(available)) or not wanted <= available:
        raise ValueError('请选择至少一个有效且不重复的分析分区')
    selected['units']['features'] = [f for f in selected['units']['features'] if f['properties']['unit_id'] in wanted]
    selected['selection_source_sha256'] = manifest_digest(manifest)
    selected['selected_unit_ids'] = sorted(wanted)
    return selected
