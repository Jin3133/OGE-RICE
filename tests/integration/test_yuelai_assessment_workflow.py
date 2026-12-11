"""Exercise Yuelai jobs, automatic demand and revision history in rollback-only PostGIS."""
import json
import os
from contextlib import nullcontext
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from oge_main.api.app import create_app
from oge_main.api.dependencies import get_database_session
from oge_main.api.routes import yuelai_assessments as routes
from oge_main.infrastructure import oge_yuelai as live
from oge_main.infrastructure.database.models import ResourceHeadRow
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials

URL = os.getenv('OGE_TEST_DATABASE_URL')
ROOT = '/api/v1/oge/assessments/yuelai-v5'
pytestmark = [pytest.mark.skipif(not URL, reason='requires migrated PostGIS test storage'), pytest.mark.usefixtures("cloud_business_transport")]


def test_job_demand_idempotency_feedback_and_failed_run_keep_history(monkeypatch):
    engine = create_engine(URL)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            with Session(bind=connection, join_transaction_mode='create_savepoint') as session:
                if session.get(ResourceHeadRow, ('oge_assessment', 'yuelai-v5')):
                    pytest.skip('requires storage without a live Yuelai assessment')
                fixture = Path(__file__).resolve().parents[2] / 'data/quality/yuelai_oge_native_v5/HGZ_YUELAI_NATIVE_V5_COUNTS.geojson'
                stats = live._stat_record(json.loads(fixture.read_text()))
                calls = []
                def submit(credentials):
                    calls.append('submit')
                    return 'job-test-yuelai', None
                monkeypatch.setattr(routes, 'database_session_factory', lambda: lambda: nullcontext(session))
                monkeypatch.setattr(routes, '_operation_guard', lambda _: nullcontext(True))
                monkeypatch.setattr(live, 'load_credentials', lambda: OgeLiveCredentials('test', 'test'))
                monkeypatch.setattr(live, 'submit_run', submit)
                monkeypatch.setattr(live, 'poll_run', lambda *_: stats)
                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                with TestClient(app) as client:
                    assert client.get(ROOT).json() is None
                    response = client.post(ROOT + '/runs', headers={'Idempotency-Key': 'test-yuelai-same-key-00001'})
                    assert response.status_code == 202
                    first = client.get(ROOT).json()
                    assert first['revision'] == 1
                    assert first['source']['process_id'] == 'job-test-yuelai'
                    assert first['reference_demand_m3'] == 51625110
                    repeat = client.post(ROOT + '/runs', headers={'Idempotency-Key': 'test-yuelai-same-key-00001'})
                    assert repeat.status_code == 202
                    assert calls == ['submit']
                    assert repeat.json()['status'] == 'succeeded'
                    patch = {
                        'expected_revision': 1,
                        'quota_record_id': first['quota']['record_id'].replace('.general.', '.advanced.'),
                        'reviewed_by': 'test', 'reason': '验证先进定额反馈更新',
                    }
                    second = client.patch(ROOT, json=patch)
                    assert second.status_code == 202
                    second_result = client.get(ROOT).json()
                    assert second_result['reference_demand_m3'] == 44891400
                    assert second_result['previous_revision'] == 1
                    assert client.patch(ROOT, json=patch).status_code == 202
                    history = client.get(ROOT + '/versions').json()
                    assert [x['revision'] for x in history] == [2, 1]
                    assert history[1] == first
                    def fail(*_):
                        raise OgeStatsError('OGE_TEST_FAILURE', 'controlled test failure')
                    monkeypatch.setattr(live, 'submit_run', fail)
                    assert client.post(ROOT + '/runs', headers={'Idempotency-Key': 'test-yuelai-failed-run-0002'}).status_code == 202
                    assert client.get(ROOT + '/runs/latest').json()['latest']['status'] == 'failed'
                    assert client.get(ROOT).json() == second_result
                    assert len(client.get(ROOT + '/versions').json()) == 2
            transaction.rollback()
    finally:
        engine.dispose()
