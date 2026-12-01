import json

from fastapi.testclient import TestClient

from oge_main.api.app import create_app
from oge_main.infrastructure import oge_candidate_stats


def _batch_env(monkeypatch):
    monkeypatch.setenv("OGE_JIANGXIA_BATCH_RESULT_ID", "a" * 32)
    monkeypatch.setenv("OGE_JIANGXIA_BATCH_USER_UUID", "11111111-2222-3333-4444-555555555555")
    monkeypatch.setenv("OGE_JIANGXIA_BATCH_TASK_NAME", "verified_test_batch")


def _mock_download(monkeypatch, content):
    calls = []

    class Download:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def iter_content(self, chunk_size):
            yield content

    def request(url, **kwargs):
        calls.append((url, kwargs))
        return Download()

    monkeypatch.setattr(oge_candidate_stats.requests, "get", request)
    return calls


def test_verified_batch_reads_cloud_geojson_without_starting_analysis(monkeypatch):
    _batch_env(monkeypatch)
    artifact = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {
                "unit_id": oge_candidate_stats.UNIT_ID,
                "positive_pixels": 45,
                "candidate_area_m2": 4500,
            },
        }],
    }
    calls = _mock_download(monkeypatch, json.dumps(artifact).encode())

    def no_compute(*args, **kwargs):
        raise AssertionError("Verified batch route must not submit a computation.")

    monkeypatch.setattr(oge_candidate_stats.requests, "post", no_compute)
    response = TestClient(create_app()).get("/api/v1/oge/candidate-stats/jiangxia/verified-batch")
    assert response.status_code == 200
    assert response.json()["positive_pixels"] == 45
    assert response.json()["candidate_area_m2"] == 4500
    assert response.json()["result_mode"] == "verified_batch"
    assert response.json()["batch_task_name"] == "verified_test_batch"
    assert len(calls) == 1 and calls[0][0] == oge_candidate_stats.BATCH_URL
    assert calls[0][1]["params"]["id"] == "a" * 32
    assert calls[0][1]["allow_redirects"] is False


def test_verified_batch_rejects_missing_artifact(monkeypatch):
    _batch_env(monkeypatch)
    _mock_download(monkeypatch, b'{"code":20001,"msg":"no data","data":null}')
    response = TestClient(create_app()).get("/api/v1/oge/candidate-stats/jiangxia/verified-batch")
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "OGE_STATS_BATCH_UNAVAILABLE"


def test_jiangxia_stats_returns_cloud_fields(monkeypatch):
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"code": 20000, "data": {"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": {
                    "unit_id": "JX1K_R07C05_SW", "positive_pixels": 37.0,
                    "candidate_area_m2": 3700.0,
                }},
            ]}}

    def request(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setenv("OGE_APP_KEY", "test-key")
    monkeypatch.setenv("OGE_NATIVE_STATS_SERVICE", "jiangxia_candidate_stats_v3")
    monkeypatch.setattr(oge_candidate_stats.requests, "post", request)
    result = TestClient(create_app()).post(
        "/api/v1/oge/candidate-stats/jiangxia", headers={"Authorization": "Bearer test-token"}
    )
    assert result.status_code == 200
    assert result.json() == {
        "unit_id": "JX1K_R07C05_SW",
        "positive_pixels": 37,
        "candidate_area_m2": 3700,
        "source": "oge_native",
        "mask_version": "v3",
        "candidate_type": "seasonal_vegetation_candidate",
    }
    assert len(calls) == 1
    url, request_kwargs = calls[0]
    assert url == (
        "https://openge.org.cn/api/management/gp-service/process/jiangxia_candidate_stats_v3/api"
    )
    assert request_kwargs["json"] == oge_candidate_stats.SCENES
    assert request_kwargs["headers"] == {
        "Authorization": "Bearer test-token", "appKey": "test-key"
    }
    assert request_kwargs["allow_redirects"] is False


def test_jiangxia_stats_requires_credentials(monkeypatch):
    monkeypatch.setenv("OGE_APP_KEY", "test-key")
    result = TestClient(create_app()).post("/api/v1/oge/candidate-stats/jiangxia")
    assert result.status_code == 401
    assert result.json()["error"]["code"] == "OGE_STATS_AUTH_REQUIRED"


def test_jiangxia_stats_rejects_inconsistent_response(monkeypatch):
    monkeypatch.setenv("OGE_APP_KEY", "test-key")

    class Response:
        status_code = 200

        def json(self):
            return {"unit_id": "JX1K_R07C05_SW", "positive_pixels": 37, "candidate_area_m2": 1}

    monkeypatch.setattr(oge_candidate_stats.requests, "post", lambda *a, **kw: Response())
    result = TestClient(create_app()).post(
        "/api/v1/oge/candidate-stats/jiangxia", headers={"Authorization": "Bearer test-token"}
    )
    assert result.status_code == 502
    assert result.json()["error"]["code"] == "OGE_STATS_RESULT_INVALID"
