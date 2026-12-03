import base64
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
import requests

from deployment.review.server_auth import configure, export_env, save_env
from oge_main.infrastructure import oge_auth as auth
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError


def jwt(exp, suffix="signature"):
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return "header."+payload+"."+suffix


class Response:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def iter_content(self, _):
        yield json.dumps(self.body).encode()


@pytest.fixture
def owner(monkeypatch, tmp_path):
    for key in ("OGE_SESSION_TOKEN", "OGE_REFRESH_TOKEN", "OGE_OAUTH_CLIENT_ID", "OGE_OAUTH_CLIENT_SECRET", "OGE_AUTH_CONFIG_FILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OGE_APP_KEY", "owner-app")
    monkeypatch.setenv("OGE_ACCOUNT_USERNAME", "owner")
    monkeypatch.setenv("OGE_ACCOUNT_PASSWORD", "owner-private-password")
    monkeypatch.setenv("OGE_AUTH_CACHE_DIR", str(tmp_path/"cache"))
    auth._REJECTED.clear()
    now = [1_800_000_000.0]
    monkeypatch.setattr(auth.time, "time", lambda: now[0])
    calls = []
    responses = []

    def post(url, **kw):
        calls.append((url, kw))
        value = responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(auth.requests, "post", post)
    return now, calls, responses


def issued(now, *, refresh="refresh-one", suffix="signature"):
    return Response({"code": 20000, "data": {"token": jwt(now+3600, suffix), "refreshToken": refresh}})


def test_first_login_cache_and_rotation_survive_provider_reload(owner):
    now, calls, responses = owner
    responses.append(issued(now[0]))
    first = auth.load_server_credentials()
    assert auth.load_server_credentials() == first
    assert len(calls) == 1
    assert calls[0][0] == "https://openge.org.cn/api/oauth/token"
    assert calls[0][1]["params"] == {"scopes": "web", "grant_type": "password"}
    assert calls[0][1]["auth"] == ("web", "oge_web_secret")
    assert calls[0][1]["data"] == {"username": "owner", "password": "owner-private-password"}
    assert first.token not in repr(first) and first.app_key not in repr(first)
    # No in-memory credential cache is required to reuse a valid token after restart.
    auth._REJECTED.clear()
    assert auth.load_server_credentials() == first
    now[0] += 3550
    responses.append(issued(now[0], refresh="refresh-two", suffix="second"))
    second = auth.load_server_credentials()
    assert second.token != first.token
    assert calls[-1][1]["data"]["refresh_token"] == "refresh-one"
    assert calls[-1][1]["data"]["username"] == "owner"
    assert calls[-1][1]["data"]["password"] == "owner-private-password"
    assert calls[-1][1]["params"]["grant_type"] == "refresh_token"
    now[0] += 3550
    responses.append(issued(now[0], refresh="refresh-three"))
    auth.load_server_credentials()
    assert calls[-1][1]["data"]["refresh_token"] == "refresh-two"
    path = auth._cache_path(auth._settings())
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600


def test_concurrent_callers_exchange_once(owner):
    now, calls, responses = owner
    responses.append(issued(now[0]))
    with ThreadPoolExecutor(max_workers=8) as pool:
        tokens = list(pool.map(lambda _: auth.load_server_credentials().token, range(8)))
    assert len(set(tokens)) == 1 and len(calls) == 1


def test_refresh_rejected_reauthenticates_owner_once(owner):
    now, calls, responses = owner
    responses.append(issued(now[0]))
    auth.load_server_credentials()
    now[0] += 3601
    responses.extend([Response({"error": "invalid_grant"}, 400), issued(now[0])])
    auth.load_server_credentials()
    assert [kw["params"]["grant_type"] for _, kw in calls] == ["password", "refresh_token", "password"]


def test_refresh_only_requires_no_owner_password(owner, monkeypatch):
    now, calls, responses = owner
    monkeypatch.delenv("OGE_ACCOUNT_USERNAME")
    monkeypatch.delenv("OGE_ACCOUNT_PASSWORD")
    monkeypatch.setenv("OGE_REFRESH_TOKEN", "initial-owner-refresh")
    responses.append(issued(now[0]))
    auth.load_server_credentials()
    assert calls[0][1]["data"] == {"refresh_token": "initial-owner-refresh"}


def test_transient_refresh_keeps_valid_token_and_backs_off(owner):
    now, calls, responses = owner
    responses.append(issued(now[0]))
    first = auth.load_server_credentials()
    now[0] += 3550
    responses.append(requests.Timeout("must not expose owner-private-password"))
    assert auth.load_server_credentials() == first
    assert auth.load_server_credentials() == first and len(calls) == 2
    now[0] += 51
    responses.append(requests.Timeout("private"))
    with pytest.raises(OgeStatsError) as err:
        auth.load_server_credentials()
    assert err.value.code == "OGE_LIVE_AUTH_UNAVAILABLE"
    assert "private" not in str(err.value)
    with pytest.raises(OgeStatsError):
        auth.load_server_credentials()
    assert len(calls) == 3


def test_server_error_does_not_attempt_password_fallback(owner):
    now, calls, responses = owner
    responses.append(issued(now[0]))
    auth.load_server_credentials()
    now[0] += 3601
    responses.append(Response({"code": 50000, "msg": "secret echoed"}))
    with pytest.raises(OgeStatsError):
        auth.load_server_credentials()
    assert len(calls) == 2 and calls[-1][1]["params"]["grant_type"] == "refresh_token"


def test_wrapped_expired_refresh_grant_can_reauthenticate(owner):
    now, calls, responses = owner
    responses.append(issued(now[0]))
    auth.load_server_credentials()
    now[0] += 3601
    responses.extend([Response({"code": 50000, "msg": "Invalid refresh token (expired)"}), issued(now[0])])
    auth.load_server_credentials()
    assert len(calls) == 3 and calls[-1][1]["params"]["grant_type"] == "password"


def test_revoked_token_renews_on_next_read_without_automatic_job_submission(owner):
    now, calls, responses = owner
    responses.append(issued(now[0]))
    first = auth.load_server_credentials()
    auth.invalidate_token(first.token)
    responses.append(issued(now[0], suffix="renewed"))
    assert auth.load_server_credentials().token != first.token
    assert len(calls) == 2 and all(url == auth.TOKEN_URL for url, _ in calls)


def test_definitive_rejection_is_redacted_and_rate_limited(owner):
    _, calls, responses = owner
    responses.append(Response({"code": 40000, "msg": "owner-private-password"}))
    for _ in range(2):
        with pytest.raises(OgeStatsError) as err:
            auth.load_server_credentials()
        assert err.value.code == "OGE_LIVE_AUTH_REJECTED"
        assert "owner-private-password" not in str(err.value)
    assert len(calls) == 1


def test_captcha_requirement_stops_unattended_password_retries(owner):
    _, calls, responses = owner
    responses.append(Response({"code": 50000, "msg": "验证码不能为空"}))
    with pytest.raises(OgeStatsError):
        auth.load_server_credentials()
    with pytest.raises(OgeStatsError, match="初始授权"):
        auth.load_server_credentials(force_renew=True)
    assert len(calls) == 1


def test_human_initial_authorization_keeps_private_owner_fields_and_reuses_cache(owner, monkeypatch, tmp_path):
    now, calls, responses = owner
    monkeypatch.delenv("OGE_ACCOUNT_USERNAME")
    monkeypatch.delenv("OGE_ACCOUNT_PASSWORD")
    config = tmp_path/"owner-profile.json"
    monkeypatch.setenv("OGE_AUTH_CONFIG_FILE", str(config))
    auth.write_private_json(config, {"app_key":"owner-app", "username":"owner", "password":"temporary-owner-password"})
    responses.append(issued(now[0]))
    auth.authorize_initial("test-manual-challenge-id", "test-human-entered-code")
    assert calls[0][1]["data"]["captchaId"] == "test-manual-challenge-id"
    assert calls[0][1]["data"]["captchaCode"] == "test-human-entered-code"
    saved = auth.private_json(config)
    assert saved["password"] == "temporary-owner-password" and saved["username"] == "owner"
    assert saved["refresh_token"] == "refresh-one"
    assert auth.load_server_credentials().token
    assert len(calls) == 1
    responses.append(issued(now[0]))
    auth.authorize_initial("another-manual-id", "another-human-code")
    assert auth.load_server_credentials().token and len(calls) == 2
    responses.append(issued(now[0], refresh="refresh-two"))
    auth.load_server_credentials(force_renew=True)
    assert calls[-1][1]["params"]["grant_type"] == "refresh_token"


def test_export_preserves_private_owner_fields_and_uses_rotated_refresh(owner, tmp_path, capsys):
    now, _, responses = owner
    responses.append(issued(now[0]))
    auth.load_server_credentials()
    responses.append(issued(now[0], refresh="latest-rotated-token"))
    auth.load_server_credentials(force_renew=True)
    envfile = tmp_path/".env.review"
    export_env(SimpleNamespace(env_file=envfile))
    text = envfile.read_text()
    assert 'OGE_REFRESH_TOKEN="latest-rotated-token"' in text
    assert 'OGE_ACCOUNT_PASSWORD="owner-private-password"' in text
    assert "owner-private-password" not in capsys.readouterr().out


def test_reconfigure_preserves_existing_grant_and_warm_cache(owner, monkeypatch, tmp_path):
    now, calls, _ = owner
    monkeypatch.delenv("OGE_ACCOUNT_USERNAME")
    monkeypatch.delenv("OGE_ACCOUNT_PASSWORD")
    monkeypatch.setattr(auth.Path, "home", lambda: tmp_path)
    config = tmp_path/"owner-profile.json"
    monkeypatch.setenv("OGE_AUTH_CONFIG_FILE", str(config))
    previous = {"app_key":"owner-app", "client_id":"web", "client_secret":"oge_web_secret", "refresh_token":"seed-refresh"}
    auth.write_private_json(config, previous)
    token = jwt(now[0]+3600)
    auth.write_private_json(auth._cache_path(previous), {"token":token, "refresh_token":"latest-refresh", "expires_at":now[0]+3600, "refresh_at":now[0]+3540, "failure_code":"OGE_LIVE_AUTH_UNAVAILABLE", "retry_after":now[0]+30})
    monkeypatch.setattr("builtins.input", lambda _: "owner")
    monkeypatch.setattr("deployment.review.server_auth.getpass.getpass", lambda _: "owner-private-password")
    configure(SimpleNamespace(env_file=None, refresh_token=False))
    saved = auth.private_json(config)
    assert saved["refresh_token"] == "latest-refresh"
    assert saved["password"] == "owner-private-password"
    assert auth.load_server_credentials().token == token
    assert len(calls) == 0
    # Repeating the same setup must not acquire the same file lock twice.
    configure(SimpleNamespace(env_file=None, refresh_token=False))
    assert auth.load_server_credentials().token == token and len(calls) == 0


def test_profile_secret_permissions_and_invalid_token_response(owner, monkeypatch, tmp_path):
    now, _, responses = owner
    monkeypatch.delenv("OGE_ACCOUNT_USERNAME")
    monkeypatch.delenv("OGE_ACCOUNT_PASSWORD")
    config = tmp_path/"private.json"
    auth.write_private_json(config, {"username": "owner", "password": "private"})
    monkeypatch.setenv("OGE_AUTH_CONFIG_FILE", str(config))
    responses.append(issued(now[0]))
    auth.load_server_credentials()
    if os.name != "nt":
        config.chmod(0o644)
        with pytest.raises(OgeStatsError, match="后台授权配置"):
            auth.load_server_credentials()


def test_invalid_grant_response_does_not_expose_credentials(owner):
    _, _, responses = owner
    responses.append(Response({"code": 20000, "data": {"token": "invalid-no-expiry"}}))
    with pytest.raises(OgeStatsError) as err:
        auth.load_server_credentials()
    assert err.value.code == "OGE_LIVE_AUTH_REJECTED"


def test_two_processes_share_one_cached_exchange(owner, tmp_path):
    counter = tmp_path/"exchange-count.txt"
    script = '''
import json,time
from pathlib import Path
from oge_main.infrastructure import oge_auth as auth
auth.time.time=lambda:1800000000.0
class Response:
    status_code=200
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def iter_content(self,_):yield json.dumps({"token": "header.eyJleHAiOjE4MDAwMDM2MDB9.signature", "refreshToken":"test-refresh"}).encode()
def post(*args,**kwargs):
    with Path(COUNTER).open("a") as f:f.write("exchange\\n")
    time.sleep(.15)
    return Response()
auth.requests.post=post
assert auth.load_server_credentials().token
'''.replace("COUNTER", repr(str(counter)))
    children = [subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
    for child in children:
        _, error = child.communicate(timeout=15)
        assert child.returncode == 0, error.decode()
    assert counter.read_text().splitlines() == ["exchange"]


def test_compose_private_env_preserves_password_characters(tmp_path):
    path = tmp_path/".env.review"
    path.write_text("OGE_REVIEW_PORT=12345\n")
    # Test exact bytes including interpolation syntax and punctuation, not a real password.
    value = "a$B${VAR}#'\"\\tail\\"
    save_env(path, {"TEST_SECRET": value})
    (tmp_path/"compose.yml").write_text('services:\n  app:\n    image: python:3.12-slim-bookworm\n    platform: linux/amd64\n    network_mode: none\n    environment:\n      TEST_SECRET: "${TEST_SECRET}"\n')
    result = subprocess.run(['docker', 'compose', '--env-file', str(path), '-p', 'oge-auth-env-test', '-f', str(tmp_path/'compose.yml'), 'run', '--rm', '--no-deps', '--pull', 'never', 'app', 'python', '-c', 'import os,json; print(json.dumps(os.getenv("TEST_SECRET")))'], capture_output=True, text=True, check=False)
    assert result.returncode == 0, "Compose must parse private configuration"
    assert json.loads(result.stdout) == value
    assert 'OGE_REVIEW_PORT=12345' in path.read_text()
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
