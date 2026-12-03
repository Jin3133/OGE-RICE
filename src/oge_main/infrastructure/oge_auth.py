"""Owner-managed OGE OAuth credentials. Never exposed through a browser API."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path

import requests

from oge_main.infrastructure.oge_candidate_stats import OGE_ORIGIN, OgeStatsError

TOKEN_URL = f"{OGE_ORIGIN}/api/oauth/token"
_LOCK = threading.Lock()
_REJECTED: set[str] = set()


@dataclass(frozen=True)
class OgeLiveCredentials:
    app_key: str = field(repr=False)
    token: str = field(repr=False)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "appKey": self.app_key}


def _error(code: str, message: str) -> OgeStatsError:
    return OgeStatsError(code, message, 503)


def private_json(path: Path) -> dict:
    """Do not follow symlinks or load other users' broadly readable secrets."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            stat = os.fstat(stream.fileno())
            if os.name != "nt" and (stat.st_uid != os.getuid() or stat.st_mode & 0o077):
                raise ValueError("private file permissions")
            data = json.load(stream)
        if not isinstance(data, dict):
            raise TypeError("private file must be an object")
        return data
    except (OSError, ValueError, TypeError):
        raise _error("OGE_LIVE_AUTH_REQUIRED", "分析服务的后台授权配置不可用，请联系平台维护人员") from None


def write_private_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=".oge-auth-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def token_expiry(token: str) -> float | None:
    try:
        parts = token.split(".")
        if len(parts) != 3 or not all(re.fullmatch(r"[A-Za-z0-9_-]+", x) for x in parts):
            return None
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        expiry = claims.get("exp") if isinstance(claims, dict) else None
        return float(expiry) if type(expiry) in (int, float) and math.isfinite(expiry) else None
    except (ValueError, TypeError):
        return None


def _settings() -> dict:
    key, token = _text(os.getenv("OGE_APP_KEY")), _text(os.getenv("OGE_SESSION_TOKEN"))
    username, password = _text(os.getenv("OGE_ACCOUNT_USERNAME")), os.getenv("OGE_ACCOUNT_PASSWORD", "")
    refresh = _text(os.getenv("OGE_REFRESH_TOKEN"))
    if username or password or refresh:
        data = {"app_key": key, "username": username, "password": password, "refresh_token": refresh}
    elif token:
        data = {"app_key": key, "token": token}
    else:
        configured = os.getenv("OGE_AUTH_CONFIG_FILE")
        path = Path(configured).expanduser() if configured else Path.home()/".config/oge-main/server-auth.json"
        if configured or path.exists():
            data = private_json(path)
        else:
            data = private_json(Path.home()/".config/oge-main/jiangxia-smoke.json")
        data = {**data, "app_key": key or data.get("app_key")}
    if not _text(data.get("app_key")):
        raise _error("OGE_LIVE_AUTH_REQUIRED", "分析服务尚未配置后台应用授权，请联系平台维护人员")
    data["app_key"] = _text(data["app_key"])
    data["client_id"] = _text(os.getenv("OGE_OAUTH_CLIENT_ID")) or _text(data.get("client_id")) or "web"
    # Public web-client parameters observed in OGE's own login module, not the owner's password.
    data["client_secret"] = os.getenv("OGE_OAUTH_CLIENT_SECRET") or data.get("client_secret") or "oge_web_secret"
    return data


def _cache_path(settings: dict) -> Path:
    identity = {k: settings.get(k) for k in ("app_key", "username", "password", "refresh_token", "client_id", "client_secret")}
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    directory = Path(os.getenv("OGE_AUTH_CACHE_DIR") or Path.home()/".cache/oge-main/auth").expanduser()
    return directory/f"{digest}.json"


@contextmanager
def _cache_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+b") as stream:
        if os.name == "nt":
            import msvcrt
            if stream.tell() == 0:
                stream.write(b"0"); stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


class _GrantRejected(Exception):
    """A definitive OAuth rejection permits a different configured grant, not a job retry."""

    def __init__(self, *, interactive: bool = False):
        self.interactive = interactive


def _exchange(settings: dict, *, refresh_token: str | None = None, captcha: dict | None = None) -> dict:
    grant = "refresh_token" if refresh_token else "password"
    data = {"refresh_token": refresh_token} if refresh_token else {
        "username": settings.get("username"), "password": settings.get("password"),
    }
    # OGE's deployed token endpoint validates owner fields even on refresh grants.
    # Keep them in the HTTPS body, never in query parameters or browser requests.
    if refresh_token and settings.get("username") and settings.get("password"):
        data.update(username=settings["username"], password=settings["password"])
    if captcha and not refresh_token:
        data.update(captcha)
    try:
        with requests.post(
            TOKEN_URL, params={"scopes": "web", "grant_type": grant},
            auth=(settings["client_id"], settings["client_secret"]), data=data,
            headers={"Accept": "application/json"}, timeout=(8, 20),
            stream=True, allow_redirects=False,
        ) as response:
            if response.status_code in (400, 401, 403):
                raise _GrantRejected()
            if response.status_code != 200:
                raise _error("OGE_LIVE_AUTH_UNAVAILABLE", "分析服务授权连接暂时不可用，后台将自动重试")
            raw = bytearray()
            for chunk in response.iter_content(8192):
                raw.extend(chunk)
                if len(raw) > 64*1024:
                    raise _error("OGE_LIVE_AUTH_UNAVAILABLE", "分析服务授权响应异常，后台将自动重试")
        payload = json.loads(raw)
    except requests.RequestException:
        raise _error("OGE_LIVE_AUTH_UNAVAILABLE", "分析服务授权连接暂时不可用，后台将自动重试") from None
    except ValueError:
        raise _error("OGE_LIVE_AUTH_UNAVAILABLE", "分析服务授权响应异常，后台将自动重试") from None
    if not isinstance(payload, dict):
        raise _error("OGE_LIVE_AUTH_UNAVAILABLE", "分析服务授权响应异常，后台将自动重试")
    message = _text(payload.get("msg") or payload.get("message")).lower()
    failed = "error" in payload or ("code" in payload and str(payload["code"]) not in {"0", "200", "20000"})
    if failed and re.search("captcha|验证码", message, re.IGNORECASE):
        raise _GrantRejected(interactive=True)
    if str(payload.get("code")) == "50000" and "error" not in payload:
        # Some OGE exceptions use its generic envelope instead of OAuth's error field.
        message = _text(payload.get("msg") or payload.get("message")).lower()
        if refresh_token and ("invalid refresh token" in message or "invalid_grant" in message
                              or "wrong client for this refresh token" in message):
            raise _GrantRejected()
        raise _error("OGE_LIVE_AUTH_UNAVAILABLE", "分析服务授权连接暂时不可用，后台将自动重试")
    if "error" in payload or ("code" in payload and str(payload["code"]) not in {"0", "200", "20000"}):
        # Never forward upstream messages: they can echo passwords or tokens.
        raise _GrantRejected()
    body = payload.get("data", payload)
    if not isinstance(body, dict):
        raise _GrantRejected()
    token = _text(body.get("access_token")) or _text(body.get("token"))
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token or any(c.isspace() for c in token):
        raise _GrantRejected()
    now = time.time()
    expiry = token_expiry(token)
    ttl = body.get("expires_in", body.get("expiresIn"))
    if type(ttl) in (int, float) and math.isfinite(ttl) and ttl > 0:
        expiry = min(expiry, now+ttl) if expiry is not None else now+ttl
    if expiry is None or expiry <= now:
        raise _GrantRejected()
    return {"token": token, "expires_at": expiry,
            "refresh_at": expiry-min(60, (expiry-now)*0.1),
            "refresh_token": _text(body.get("refresh_token")) or _text(body.get("refreshToken")) or refresh_token or "",
            "renewal_method": grant, "obtained_at": now}


def _managed_credentials(settings: dict, *, force_renew: bool) -> OgeLiveCredentials:
    path = _cache_path(settings)
    with _LOCK, _cache_lock(path):
        cached = private_json(path) if path.exists() else {}
        now = time.time()
        token = cached.get("token", "")
        rejected = token in _REJECTED
        if cached.get("requires_initial_authorization"):
            raise _error("OGE_LIVE_AUTH_REQUIRED", "分析服务需要维护人员完成一次初始授权")
        if not force_renew and not rejected and token and cached.get("refresh_at", 0) > now:
            return OgeLiveCredentials(settings["app_key"], token)
        if not force_renew and cached.get("retry_after", 0) > now:
            if not force_renew and not rejected and token and cached.get("expires_at", 0) > now:
                return OgeLiveCredentials(settings["app_key"], token)
            raise _error(cached.get("failure_code", "OGE_LIVE_AUTH_UNAVAILABLE"),
                         "分析服务授权正在恢复，请稍后重试或联系平台维护人员")
        refresh = _text(cached.get("refresh_token")) or _text(settings.get("refresh_token"))
        try:
            if refresh:
                try:
                    updated = _exchange(settings, refresh_token=refresh)
                except _GrantRejected:
                    if not settings.get("username") or not settings.get("password"):
                        raise
                    updated = _exchange(settings)
            else:
                if not settings.get("username") or not settings.get("password"):
                    raise _GrantRejected()
                updated = _exchange(settings)
        except (_GrantRejected, OgeStatsError) as error:
            code = error.code if isinstance(error, OgeStatsError) else "OGE_LIVE_AUTH_REJECTED"
            if isinstance(error, _GrantRejected) and error.interactive:
                code = "OGE_LIVE_AUTH_REQUIRED"
                cached["requires_initial_authorization"] = True
            cached.update({"retry_after": now+(30 if code == "OGE_LIVE_AUTH_UNAVAILABLE" else 300), "failure_code": code})
            write_private_json(path, cached)
            if not force_renew and not rejected and token and cached.get("expires_at", 0) > now:
                return OgeLiveCredentials(settings["app_key"], token)
            raise _error(code, "分析服务正在恢复连接，请稍后重试") from None
        _REJECTED.discard(token)
        write_private_json(path, updated)
        return OgeLiveCredentials(settings["app_key"], updated["token"])


def authorize_initial(captcha_id: str, captcha_code: str) -> None:
    """One human-solved normal login; retain the owner's private server authorization."""
    settings = _settings()
    if not settings.get("username") or not settings.get("password"):
        raise _error("OGE_LIVE_AUTH_REQUIRED", "请先由部署维护人员运行 configure 输入初始授权账号")
    if os.getenv("OGE_ACCOUNT_USERNAME") or os.getenv("OGE_ACCOUNT_PASSWORD"):
        raise _error("OGE_LIVE_AUTH_REQUIRED", "请在部署维护终端的私有配置中完成初始授权，再导出部署配置")
    old_path = _cache_path(settings)
    with _LOCK, _cache_lock(old_path):
        try:
            updated = _exchange(settings, captcha={"captchaId": captcha_id, "captchaCode": captcha_code})
        except _GrantRejected:
            raise _error("OGE_LIVE_AUTH_REQUIRED", "初始授权未通过，请重新运行 authorize 并手动完成新的验证码") from None
        if not updated.get("refresh_token"):
            raise _error("OGE_LIVE_AUTH_REQUIRED", "平台未签发刷新令牌，尚不能完成自动续期配置")
        refresh_settings = {key: settings[key] for key in ("app_key", "client_id", "client_secret", "username", "password")}
        refresh_settings["refresh_token"] = updated["refresh_token"]
        path = Path(os.getenv("OGE_AUTH_CONFIG_FILE") or Path.home()/".config/oge-main/server-auth.json")
        new_path = _cache_path(refresh_settings)
        guard = _cache_lock(new_path) if new_path != old_path else nullcontext()
        with guard:
            write_private_json(new_path, updated)
            write_private_json(path, refresh_settings)
        if new_path != old_path:
            old_path.unlink(missing_ok=True)


def load_server_credentials(*, force_renew: bool = False) -> OgeLiveCredentials:
    try:
        settings = _settings()
        if settings.get("username") or settings.get("password") or settings.get("refresh_token"):
            return _managed_credentials(settings, force_renew=force_renew)
        if force_renew:
            raise _error("OGE_LIVE_AUTH_REQUIRED", "后台尚未配置自动续期，请由部署维护人员完成授权配置")
        token = _text(settings.get("token"))
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        expiry = token_expiry(token)
        if expiry is None:
            raise _error("OGE_LIVE_AUTH_REQUIRED", "分析服务后台令牌不完整，请联系平台维护人员")
        if expiry <= time.time():
            raise _error("OGE_LIVE_AUTH_EXPIRED", "分析服务后台授权已到期，请联系平台维护人员")
        return OgeLiveCredentials(settings["app_key"], token)
    except OSError:
        raise _error("OGE_LIVE_AUTH_REQUIRED", "分析服务后台授权缓存不可用，请联系平台维护人员") from None


def invalidate_token(token: str) -> None:
    """The next GET recovery step renews; this function never resubmits a cloud job."""
    with _LOCK:
        if len(_REJECTED) > 100:
            _REJECTED.clear()
        _REJECTED.add(token)
