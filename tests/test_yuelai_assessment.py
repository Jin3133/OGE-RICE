import json
from pathlib import Path

import pytest
from oge_business_helper import service_result

from oge_main.application.yuelai_assessment import (
    DEFAULT_QUOTA_ID,
    assessment_from_cloud,
    configuration,
    source_from_stats,
)
from oge_main.infrastructure import oge_irrigation as business
from oge_main.infrastructure import oge_yuelai as live
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials

FIXTURE = Path(__file__).resolve().parents[1] / 'data/quality/yuelai_oge_native_v5/HGZ_YUELAI_NATIVE_V5_COUNTS.geojson'
CREDS = OgeLiveCredentials('test-app', 'test-token')


def derive_assessment(source, **kwargs):
    # Test transport: execute the actual OGE script with SDK doubles, then ingest it.
    quota = kwargs.get('quota_record_id', DEFAULT_QUOTA_ID)
    request = business.parameters(source.model_dump(), quota)
    result = service_result(request)
    return assessment_from_cloud(source, result, business_process_id='job-business-test',
        business_operation_id='op-business-test', request_sha256=business.request_digest(request), **kwargs)


def cloud_payload():
    return json.loads(FIXTURE.read_text())


def test_real_cloud_result_automatically_uses_jiangsu_seasonal_quota():
    stats = live._stat_record(cloud_payload())
    source = source_from_stats(stats, operation_id='test-op', process_id='job-test', service_name=live.SERVICE_NAME)
    result = derive_assessment(source, revision=1)
    assert result.source.candidate_area_m2 == 74819000
    assert result.candidate_area_mu == 112228.5
    assert result.quota.record_id == DEFAULT_QUOTA_ID
    assert result.quota.scope == 'seasonal'
    assert result.reference_demand_m3 == 51625110
    assert result.geometry['type'] == 'MultiPolygon'
    assert len(result.quota_options) == 4


def test_feedback_changes_quota_and_preserves_previous_snapshot():
    source = source_from_stats(live._stat_record(cloud_payload()), operation_id='op', process_id='job', service_name=live.SERVICE_NAME)
    first = derive_assessment(source, revision=1)
    second = derive_assessment(
        source, revision=2, previous_revision=1,
        quota_record_id=DEFAULT_QUOTA_ID.replace('.general.', '.advanced.'),
        reviewed_by='operator', reason='调整为先进定额',
    )
    assert first.quota.value_m3_per_mu == 460
    assert first.reference_demand_m3 == 51625110
    assert second.quota.value_m3_per_mu == 400
    assert second.reference_demand_m3 == 44891400
    assert second.previous_revision == 1 and second.source == first.source
    with pytest.raises((ValueError, KeyError)):
        derive_assessment(source, revision=3, quota_record_id='hubei-wrong-region')


def test_configuration_has_fixed_boundary_and_source_without_a_fake_result():
    config = configuration()
    assert config.unit_id == 'HGZ_YUELAI'
    assert config.coverage_id == live.COVERAGE_ID
    assert config.default_quota.value_m3_per_mu == 460
    assert 'candidate_area_m2' not in config.model_dump()


def test_submission_uses_only_the_published_yuelai_service(monkeypatch):
    calls = []
    def request(method, url, credentials, **kwargs):
        calls.append((method, url, kwargs))
        return {'code': 20000, 'data': {'processId': 'job-yuelai'}}
    monkeypatch.setattr(live, '_request', request)
    assert live.submit_run(CREDS) == ('job-yuelai', None)
    assert calls == [('POST', 'https://openge.org.cn/api/management/gp-service/process/yuelai_candidate_stats_v5/api', {'json': {'coverageID': live.COVERAGE_ID, 'ndviThreshold': 0.25}})]


def test_poll_downloads_only_this_job_geojson(monkeypatch):
    calls = []
    def request(method, url, credentials, **kwargs):
        calls.append((method, url))
        if url.endswith('/download'):
            assert kwargs == {'params': {'id': 99}}
            return cloud_payload()
        return {'code': 20000, 'data': {'recordId': 'job-yuelai', 'resultFileStatus': 1, 'id': 99, 'algorithmResultName': 'yuelai.geojson'}}
    monkeypatch.setattr(live, '_request', request)
    assert live.poll_run('job-yuelai', CREDS).positive_pixels == 748190
    assert len(calls) == 2
    with pytest.raises(OgeStatsError) as error:
        live.poll_run('job-another', CREDS)
    assert error.value.code == 'OGE_LIVE_PROCESS_INVALID'


def test_ready_raster_does_not_fall_back_to_previous_batch(monkeypatch):
    monkeypatch.setattr(live, '_request', lambda *a, **k: {'code': 20000, 'data': {'recordId': 'job-test', 'id': 12, 'resultFileStatus': 1, 'algorithmResultName': 'yuelai.tif'}})
    with pytest.raises(OgeStatsError) as error:
        live.poll_run('job-test', CREDS)
    assert error.value.code == 'OGE_LIVE_OUTPUT_NOT_STRUCTURED'


def test_different_coverage_or_empty_observation_cannot_replace_result():
    payload = cloud_payload()
    payload['features'][0]['properties']['coverage_id'] = 'other-scene'
    with pytest.raises(OgeStatsError):
        live._stat_record(payload)
    payload = cloud_payload()
    payload['features'][0]['properties']['observed_pixels'] = 0
    with pytest.raises(ValueError):
        live._stat_record(payload)
