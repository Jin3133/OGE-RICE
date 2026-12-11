"""Saved-task isolation and version binding with rollback-only PostGIS and fake OGE I/O."""
import json
import os
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from oge_main.api.app import create_app
from oge_main.api.dependencies import get_database_session
from oge_main.api.routes import yuelai_assessments as routes
from oge_main.infrastructure import oge_yuelai as live
from oge_main.infrastructure.database.models import OperationRow
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials

URL = os.getenv('OGE_TEST_DATABASE_URL')
ROOT = '/api/v1/oge/assessments/yuelai-v5'
pytestmark = [pytest.mark.skipif(not URL, reason='requires migrated PostGIS'), pytest.mark.usefixtures("cloud_business_transport")]


def test_saved_tasks_pin_inputs_isolate_results_and_feedback(monkeypatch):
    engine = create_engine(URL)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            with Session(bind=connection, join_transaction_mode='create_savepoint') as session:
                fixture = Path(__file__).resolve().parents[2] / 'data/quality/yuelai_oge_service_v5/oge-service-counts.geojson'
                stats = live._stat_record(json.loads(fixture.read_text()))
                calls = []
                def submit(_credentials):
                    calls.append('submit')
                    return f'job-saved-task-test-{len(calls)}', stats
                monkeypatch.setattr(routes, 'database_session_factory', lambda: lambda: nullcontext(session))
                monkeypatch.setattr(routes, '_operation_guard', lambda _: nullcontext(True))
                monkeypatch.setattr(live, 'load_credentials', lambda: OgeLiveCredentials('test', 'test'))
                monkeypatch.setattr(live, 'submit_run', submit)
                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                with TestClient(app) as client:
                    before = client.get(ROOT).json()
                    features = client.get('/api/v1/reference-areas').json()['features']
                    area = next(f for f in features if f['properties']['area_id'] == 'oge.yuelai.analysis.v1')
                    payload = {
                        'name': '悦来已保存任务测试', 'analysis_year': 2025, 'season': 'single_season_rice',
                        'growth_stage_code': 'full_season', 'growth_stage_name': '整季',
                        'analysis_start': '2025-08-01', 'analysis_end': '2025-10-31',
                        'quota_value_m3_per_mu': 400, 'quota_source': '江苏灌溉定额库', 'quota_scope': 'seasonal',
                        'quota_record_id': 'jiangsu-sushuijie-2025-2.tongnan_yangtze_plain.rice.advanced.p50',
                        'area': {'method': 'reference_area', 'source_area_id': 'oge.yuelai.analysis.v1', 'geometry': area['geometry']},
                        'created_by': 'saved-task.integration',
                    }
                    drafts = '/api/v1/analysis-task-drafts'
                    created = client.post(drafts, json=payload, headers={'Idempotency-Key': 'saved-yuelai-create-001'})
                    assert created.status_code == 201, created.text
                    task = created.json()
                    draft_id = task['draft_id']; query = {'draft_id': draft_id}
                    request = {'draft_id': draft_id, 'expected_revision': 1}
                    headers = {'Idempotency-Key': 'saved-yuelai-run-001'}
                    assert client.get(ROOT, params=query).json() is None
                    wrong = client.post(ROOT+'/runs', json={**request, 'expected_revision': 2}, headers=headers)
                    assert wrong.status_code == 409 and calls == []
                    result = client.post(ROOT+'/runs', json=request, headers=headers)
                    assert result.status_code == 202, result.text
                    first = client.get(ROOT, params=query).json()
                    assert first['task']['draft_id'] == draft_id and first['task']['revision'] == 1
                    assert first['quota']['value_m3_per_mu'] == 400 and first['reference_demand_m3'] == 44891400
                    assert first['source']['process_id'] == 'job-saved-task-test-1'
                    assert client.post(ROOT+'/runs', json=request, headers=headers).status_code == 202
                    assert calls == ['submit']
                    feedback = {'expected_revision': 1, 'quota_record_id': payload['quota_record_id'].replace('.advanced.', '.general.'), 'reviewed_by': 'test', 'reason': '反馈调整常规定额'}
                    second = client.patch(ROOT, params=query, json=feedback)
                    assert second.status_code == 202
                    second_result = client.get(ROOT, params=query).json()
                    assert second_result['reference_demand_m3'] == 51625110
                    assert second_result['source'] == first['source']
                    assert client.patch(ROOT, params=query, json=feedback).status_code == 202
                    assert len(client.get(ROOT+'/versions', params=query).json()) == 2
                    assert client.get(ROOT).json() == before
                    # A second saved task shares the scene, but never shares result storage.
                    other = client.post(drafts, json={**payload, 'name': '悦来第二任务', 'quota_value_m3_per_mu': 460, 'quota_record_id': feedback['quota_record_id']}, headers={'Idempotency-Key': 'saved-yuelai-create-002'}).json()
                    other_request = {'draft_id': other['draft_id'], 'expected_revision': 1}
                    assert client.post(ROOT+'/runs', json=other_request, headers=headers).status_code == 202
                    other_result = client.get(ROOT, params={'draft_id': other['draft_id']}).json()
                    assert other_result['revision'] == 1 and other_result['source']['process_id'] == 'job-saved-task-test-2'
                    assert other_result['assessment_id'] != first['assessment_id']
                    assert len(calls) == 2
                    assert client.get(ROOT+'/runs/latest', params=query).json()['latest']['task']['draft_id'] == draft_id
                    assert len(client.get(ROOT+'/task-runs').json()) >= 2
                    # Editing a task does not change already stored result provenance.
                    revised = client.post(f'{drafts}/{draft_id}/versions', json={**payload, 'expected_revision': 1, 'change_reason': '修订已保存参数'}, headers={'Idempotency-Key': 'saved-yuelai-revise-001'})
                    assert revised.status_code == 201, revised.text
                    stale = client.post(ROOT+'/runs', json=request, headers={'Idempotency-Key': 'saved-yuelai-stale-run'})
                    assert stale.status_code == 409
                    assert client.get(ROOT, params=query).json()['task']['revision'] == 1
                    assert len(calls) == 2
                    session.add(OperationRow(
                        operation_id='test-saved-task-uncertain', operation_type=routes.LIVE_OPERATION,
                        status='failed', submitted_by='test', target_resource_type=routes.RESOURCE_TYPE,
                        target_resource_id=routes.assessment_key(draft_id), submitted_at=datetime.now(UTC),
                        error_code='OGE_LIVE_SUBMISSION_UNCERTAIN', request_payload={},
                    ))
                    session.commit()
                    uncertain = client.post(ROOT+'/runs', json={**request, 'expected_revision': 2},
                        headers={'Idempotency-Key': 'saved-yuelai-uncertain-check'})
                    assert uncertain.status_code == 409
                    assert uncertain.json()['error']['code'] == 'OGE_LIVE_SUBMISSION_UNCERTAIN'
                    assert len(calls) == 2
            transaction.rollback()
    finally:
        engine.dispose()
