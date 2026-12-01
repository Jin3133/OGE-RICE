import base64
import json

import pytest

from oge_main.infrastructure import oge_live_run as live
from oge_main.infrastructure.oge_candidate_stats import UNIT_ID, OgeStatsError

CREDENTIALS = live.OgeLiveCredentials("test-app", "test-token")
PROCESS = "job-test-only"
STAT = {"unit_id": UNIT_ID, "positive_pixels": 42, "candidate_area_m2": 4200}


def test_submission_accepts_job_id_and_uses_published_gateway(monkeypatch):
    calls = []
    monkeypatch.delenv("OGE_JIANGXIA_LIVE_SERVICE", raising=False)

    def request(method, url, credentials, **kw):
        calls.append((method, url, kw))
        return {"code": 20000, "data": {"processId": PROCESS}}

    monkeypatch.setattr(live, "_request", request)
    assert live.submit_run(CREDENTIALS) == (PROCESS, None)
    assert calls == [(
        "POST",
        "https://openge.org.cn/api/management/gp-service/process/jiangxia_candidate_stats_v3/api",
        {"json": live.SCENES},
    )]


@pytest.mark.parametrize("service", [live.GEOJSON_SERVICE_NAME, live.GEOJSON_V6_SERVICE_NAME])
def test_geojson_release_submits_only_to_selected_service(monkeypatch, service):
    calls = []
    monkeypatch.setenv("OGE_JIANGXIA_LIVE_SERVICE", service)

    def request(method, url, credentials, **kw):
        calls.append((method, url))
        return {"code": 20000, "data": {"processId": PROCESS}}

    monkeypatch.setattr(live, "_request", request)
    assert live.submit_run(CREDENTIALS) == (PROCESS, None)
    assert calls == [(
        "POST",
        (
            "https://openge.org.cn/api/management/gp-service/process/"
            f"{service}/api"
        ),
    )]


def test_gateway_rejection_keeps_useful_platform_error_but_redacts_credentials(monkeypatch):
    monkeypatch.setattr(live, "_request", lambda *args, **kw: {
        "code": 50000,
        "msg": "FeatureCollection 输出错误\nBearer test-token test-app https://example.com/private?t=secret",
    })
    with pytest.raises(OgeStatsError) as err:
        live.submit_run(CREDENTIALS)
    assert err.value.code == "OGE_LIVE_UPSTREAM_REJECTED"
    assert "FeatureCollection 输出错误" in str(err.value)
    assert all(x not in str(err.value) for x in ("test-token", "test-app", "secret"))


def test_process_tracks_only_this_job_and_reads_structured_result(monkeypatch):
    response = {"code": 20000, "data": {"processId": PROCESS, "status": "running"}}
    monkeypatch.setattr(live, "_request", lambda *args, **kw: response)
    assert live.poll_run(PROCESS, CREDENTIALS) is None
    response["data"].update({"resultList": [{"jsonResult": json.dumps(STAT)}]})
    result = live.poll_run(PROCESS, CREDENTIALS)
    assert result.candidate_area_m2 == 4200
    response["data"]["processId"] = "another-job"
    with pytest.raises(OgeStatsError) as err:
        live.poll_run(PROCESS, CREDENTIALS)
    assert err.value.code == "OGE_LIVE_PROCESS_INVALID"


def test_ready_tif_is_not_the_area_or_a_fallback_to_old_batch(monkeypatch):
    calls = []

    def request(method, url, *args, **kw):
        calls.append(url)
        return {"code": 20000, "data": {
            "id": 17169, "recordId": PROCESS, "resultStatus": 1, "resultFileStatus": 1,
            "algorithmResultName": "output.tif", "jsonResult": None,
            "bandStats": None, "vectorTms": None,
        }}

    monkeypatch.setattr(live, "_request", request)
    with pytest.raises(OgeStatsError) as err:
        live.poll_run(PROCESS, CREDENTIALS)
    assert err.value.code == "OGE_LIVE_OUTPUT_NOT_STRUCTURED"
    assert "只返回 TIF" in str(err.value)
    assert len(calls) == 1


def test_ready_geojson_with_actual_oge_record_field_is_downloaded(monkeypatch):
    def request(method, url, *args, **kw):
        if url.endswith("/download"):
            assert method == "GET" and kw["params"] == {"id": 42}
            return {"type": "FeatureCollection", "features": [{"properties": STAT}]}
        return {"code": 20000, "data": {
            "id": 42, "recordId": PROCESS, "resultStatus": 1, "resultFileStatus": 1,
            "algorithmResultName": "output.geojson",
        }}

    monkeypatch.setattr(live, "_request", request)
    assert live.poll_run(PROCESS, CREDENTIALS).candidate_area_m2 == 4200


@pytest.mark.parametrize("token,code", [
    ("eyFake.eyIncomplete", "OGE_LIVE_AUTH_REQUIRED"),
    ("head." + base64.urlsafe_b64encode(b'{"exp":1}').decode().rstrip("=") + ".signature",
     "OGE_LIVE_AUTH_EXPIRED"),
])
def test_incomplete_or_expired_login_is_blocked_locally(monkeypatch, token, code):
    monkeypatch.setenv("OGE_JIANGXIA_LIVE_ENABLED", "1")
    monkeypatch.setenv("OGE_APP_KEY", "test-app")
    monkeypatch.setenv("OGE_SESSION_TOKEN", token)
    with pytest.raises(OgeStatsError) as err:
        live.load_credentials()
    assert err.value.code == code
