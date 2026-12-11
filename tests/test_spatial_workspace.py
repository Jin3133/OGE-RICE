import copy
import json

import pytest
from oge_business_helper import service_result

from oge_main.application import spatial_workspace as workspace
from oge_main.application.yuelai_assessment import DEFAULT_QUOTA_ID


def manifest():
    features = []
    for index, count in enumerate([35, 20, 19, 26]):
        features.append({'type': 'Feature', 'id': str(index),
            'geometry': {'type': 'Polygon', 'coordinates': [[[121, 32], [121.01, 32], [121.01, 32.01], [121, 32]]]},
            'properties': {'unit_id': str(index), 'name': '分析分区'+str(index), 'positive_pixels': count,
                           'observed_pixels': 100, 'pixel_area_m2': 100.0}})
    return {'manifest_version': 'yuelai-spatial-v1', 'source_process_id': 'job-spatial-test',
            'service_name': 'spatial-test', 'coverage_id': 'test-coverage', 'analysis_date': '2025-08-25',
            'units': {'type': 'FeatureCollection', 'features': features},
            'mask': {'record_id': 18304, 'media_type': 'image/tiff'}}


def test_manifest_validation_rejects_non_numeric_counts_and_duplicate_units(monkeypatch, tmp_path):
    path = tmp_path/'manifest.json'
    monkeypatch.setenv('OGE_SPATIAL_MANIFEST_PATH', str(path))
    original = manifest()
    path.write_text(json.dumps(original))
    assert len(workspace.load_manifest()['units']['features']) == 4
    bad = copy.deepcopy(original)
    bad['units']['features'][0]['properties']['positive_pixels'] = 'OGEGeometry(...)'
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        workspace.load_manifest()
    bad = copy.deepcopy(original)
    bad['units']['features'][1]['properties']['unit_id'] = '0'
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        workspace.load_manifest()


def test_selected_units_only_use_existing_source_and_cloud_values(monkeypatch, tmp_path):
    original = manifest()
    selected = workspace.select_units(original, ['0', '1'])
    parameters = workspace.business_parameters(selected, DEFAULT_QUOTA_ID)
    assert len(json.loads(parameters['unitsJson'])) == 2
    assert len(original['units']['features']) == 4
    result = service_result(parameters)
    value = workspace.assemble_workspace(selected, result, process_id='job-business-test', operation_id='op-test',
        quota_record_id=DEFAULT_QUOTA_ID, revision=1, updated_at='2026-12-10T00:00:00+00:00')
    assert value['status'] == 'ready' and value['metrics']['unit_count'] == 2
    assert value['metrics']['reference_demand_m3'] == result.total_reference_demand_m3
    assert value['selected_unit_ids'] == ['0', '1']
    assert value['units']['features'][0]['properties']['reference_demand_m3'] == result.units[0].reference_demand_m3
    assert value['source']['source_process_id'] == 'job-spatial-test'
    assert value['calculation']['process_id'] == 'job-business-test'
    monkeypatch.setattr(workspace, 'VERIFIED_SNAPSHOT_PATH', tmp_path/'verified.json')
    workspace.write_verified_snapshot(value)
    assert workspace.read_verified_snapshot(original)['revision'] == 1
    changed = copy.deepcopy(original); changed['source_process_id'] = 'job-another-source'
    assert workspace.read_verified_snapshot(changed) is None


@pytest.mark.parametrize('ids', [[], ['unknown'], ['0', '0']])
def test_selection_rejects_empty_unknown_or_duplicate_ids(ids):
    with pytest.raises(ValueError):
        workspace.select_units(manifest(), ids)


def test_mask_uses_same_origin_relay_without_inventing_nodata():
    view = workspace.mask_view(manifest())
    assert view['available'] and view['url'] == '/api/v1/spatial-workspace/mask'
    assert 'nodata' not in view
    assert workspace.mask_view(None)['available'] is False


def test_a_different_cloud_source_cannot_be_attached_to_local_geometry():
    source = manifest()
    result = service_result(workspace.business_parameters(source, DEFAULT_QUOTA_ID))
    result.units[0].source_process_id = 'job-different'
    with pytest.raises(ValueError):
        workspace.assemble_workspace(source, result, process_id='job-business-test', operation_id='op-test',
            quota_record_id=DEFAULT_QUOTA_ID, revision=1, updated_at='2026-12-10T00:00:00+00:00')


def test_original_mask_cache_supports_range_without_oge_credentials(monkeypatch, tmp_path):
    import hashlib

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from oge_main.api.dependencies import get_database_session
    from oge_main.api.routes import spatial_workspace as route

    root = tmp_path
    relative = 'data/derived/spatial-workspace/yuelai-v1/mask-test.tif'
    path = root/relative
    path.parent.mkdir(parents=True)
    content = b'II*\x00'+bytes(range(60))
    path.write_bytes(content)
    source = manifest()
    source['mask'].update(local_path=relative, source_sha256=hashlib.sha256(content).hexdigest())
    monkeypatch.setattr(workspace, 'ROOT', root)
    monkeypatch.setattr(route, '_manifest', lambda: source)
    monkeypatch.setattr(route, 'load_server_credentials', lambda: pytest.fail('Existing original mask requires no owner login'))
    app = FastAPI(); app.include_router(route.router, prefix='/api/v1')
    app.dependency_overrides[get_database_session] = lambda: None
    with TestClient(app) as client:
        response = client.get('/api/v1/spatial-workspace/mask', headers={'Range': 'bytes=0-7'})
        assert response.status_code == 206
        assert response.content == content[:8]
        assert response.headers['content-range'] == 'bytes 0-7/64'


def test_database_outage_returns_actionable_http_error(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.exc import SQLAlchemyError

    from oge_main.api.dependencies import get_database_session
    from oge_main.api.errors import install_exception_handlers
    from oge_main.api.routes import spatial_workspace as route

    def fail(*args, **kwargs):
        raise SQLAlchemyError('test-only database outage')
    monkeypatch.setattr(route, '_manifest', lambda: None)
    monkeypatch.setattr(route, '_snapshot', fail)
    app = FastAPI(); app.include_router(route.router, prefix='/api/v1'); install_exception_handlers(app)
    app.dependency_overrides[get_database_session] = lambda: None
    with TestClient(app) as client:
        response = client.get('/api/v1/spatial-workspace/current')
        assert response.status_code == 503
        assert response.json()['error']['code'] == 'SPATIAL_DATABASE_UNAVAILABLE'
