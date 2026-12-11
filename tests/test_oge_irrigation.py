import base64
import json

import pytest
from oge_business_helper import request_for_units, service_payload, service_result, unit_request

from oge_main.infrastructure import oge_irrigation as cloud
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials


def test_cloud_script_matches_known_quotas_and_original_area():
    for level, expected in [('general.p50', 51625110), ('advanced.p50', 44891400)]:
        result = service_result(request_for_units([unit_request(quota=level)]))
        unit = result.units[0]
        assert unit.candidate_area_m2 == 74819000
        assert unit.candidate_area_mu == 112228.5
        assert unit.reference_demand_m3 == expected
        assert unit.demand_share == 1 and unit.attention_level == 'high'
        assert result.execution_location == 'OGE'


def test_cloud_grades_threshold_edges_and_zero_total():
    units = [unit_request(str(i), count) for i, count in enumerate([35, 20, 19, 26])]
    result = service_result(request_for_units(units))
    assert [u.attention_level for u in result.units] == ['high', 'medium', 'low', 'medium']
    assert [u.demand_share for u in result.units] == [.35, .2, .19, .26]
    zero = service_result(request_for_units([unit_request(count=0)]))
    assert zero.total_reference_demand_m3 == 0 and zero.units[0].attention_level == 'low'


@pytest.mark.parametrize('change', [
    {'positive_pixels': -1}, {'positive_pixels': True}, {'observed_pixels': 0},
    {'pixel_area_m2': float('nan')}, {'quota_record_id': 'unpublished.quota'},
])
def test_cloud_rejects_invalid_source_or_unpublished_quota(change):
    unit = {**unit_request(), **change}
    with pytest.raises((ValueError, KeyError)):
        service_payload(request_for_units([unit]))


def test_adapter_rejects_wrong_lineage_and_nonfinite_demand():
    request = request_for_units([unit_request()])
    payload = service_payload(request)
    props = payload['features'][0]['properties']
    units = json.loads(base64.b64decode(props['units_base64']))
    units[0]['source_process_id'] = 'job-another'
    props['units_base64'] = base64.b64encode(json.dumps(units).encode()).decode()
    with pytest.raises(OgeStatsError):
        cloud.parse_result(payload, request)
    units[0]['source_process_id'] = 'job-cloud-source'
    units[0]['reference_demand_m3'] = float('nan')
    props['units_base64'] = base64.b64encode(json.dumps(units).encode()).decode()
    with pytest.raises(OgeStatsError):
        cloud.parse_result(payload, request)


def test_submit_and_poll_use_separate_cloud_service_and_same_job(monkeypatch):
    request = request_for_units([unit_request()])
    calls = []
    def transport(method, url, credentials, **kwargs):
        calls.append((method, url, kwargs))
        if method == 'POST':
            assert kwargs['json'] == request
            return {'code': 20000, 'data': {'processId': 'job-business-1'}}
        if url.endswith('/download'):
            assert kwargs['params'] == {'id': 701}
            return service_payload(request)
        return {'code': 20000, 'data': {'recordId': 'job-business-1', 'id': 701,
                'resultFileStatus': 1, 'algorithmResultName': 'business.geojson'}}
    monkeypatch.setattr(cloud, '_request', transport)
    credentials = OgeLiveCredentials('test', 'test')
    assert cloud.submit_run(credentials, request) == ('job-business-1', None)
    result = cloud.poll_run('job-business-1', credentials, request)
    assert result.units[0].reference_demand_m3 == 51625110
    assert len(calls) == 3 and sum(c[0] == 'POST' for c in calls) == 1
    assert calls[0][1].endswith('/process/irrigation_business_v3/api')
    with pytest.raises(OgeStatsError):
        cloud.poll_run('job-wrong', credentials, request)


def test_oge_runtime_can_inject_the_json_parameter_as_an_already_decoded_list():
    payload = request_for_units([unit_request()])
    payload['unitsJson'] = json.loads(payload['unitsJson'])
    raw = service_payload(payload)
    values = json.loads(base64.b64decode(raw['features'][0]['properties']['units_base64']))
    assert values[0]['reference_demand_m3'] == 51625110


def test_numeric_platform_failure_is_terminal_instead_of_polling_forever(monkeypatch):
    monkeypatch.setattr(cloud, '_request', lambda *args, **kwargs: {
        'code': 20000, 'data': {'recordId': 'job-numeric-failure', 'resultStatus': 2,
                              'resultFileStatus': 0, 'message': 'DAG格式错误，非标准JSON'}})
    with pytest.raises(OgeStatsError) as error:
        cloud.poll_run('job-numeric-failure', OgeLiveCredentials('test', 'test'), request_for_units([unit_request()]))
    assert error.value.code == 'OGE_LIVE_JOB_FAILED'
