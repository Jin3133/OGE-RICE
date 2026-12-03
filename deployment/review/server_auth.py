"""Operator-only setup/check. Passwords are entered locally, never CLI arguments."""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import requests

from oge_main.infrastructure.oge_auth import (
    _cache_lock,
    _cache_path,
    _settings,
    authorize_initial,
    load_server_credentials,
    private_json,
    token_expiry,
    write_private_json,
)
from oge_main.infrastructure.oge_candidate_stats import OGE_ORIGIN, OgeStatsError


def _env_value(value: str) -> str:
    # Compose double quotes use shell-like interpolation; $$ preserves literal $.
    if any(c in value for c in "\n\r\0"):
        raise ValueError("配置值不能包含换行或空字符")
    return json.dumps(value, ensure_ascii=False).replace("$", "$$")


def save_env(path: Path, values: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    names = set(values)
    lines = [line for line in lines if not any(re.match(rf"\s*(?:export\s+)?{name}\s*=", line) for name in names)]
    lines.extend(name+"="+_env_value(value) for name, value in values.items())
    # Use the same private, atomic writer, while keeping a plain Compose env file.
    import tempfile
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".oge-env-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write("\n".join(lines)+"\n")
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def configure(args) -> None:
    if args.env_file and not args.refresh_token:
        raise ValueError("请先运行 configure 和 authorize 完成初始授权，再用 export-env 写入部署配置")
    legacy = Path.home()/".config/oge-main/jiangxia-smoke.json"
    old = private_json(legacy) if legacy.exists() else {}
    path = Path(os.getenv("OGE_AUTH_CONFIG_FILE") or Path.home()/".config/oge-main/server-auth.json")
    previous = private_json(path) if path.exists() else {}
    key = os.getenv("OGE_APP_KEY") or previous.get("app_key") or old.get("app_key") or getpass.getpass("OGE AppKey（隐藏输入）: ").strip()
    data = {"app_key": key, "client_id": "web", "client_secret": "oge_web_secret"}
    if args.refresh_token:
        data["refresh_token"] = getpass.getpass("OGE refreshToken（隐藏输入）: ").strip()
        if not data["refresh_token"]:
            raise ValueError("需要填写部署者的 refreshToken")
    else:
        username = input("OGE 登录账号: ").strip()
        password = getpass.getpass("OGE 登录密码（隐藏输入）: ")
        if not username or not password:
            raise ValueError("需要填写部署者的账号和密码")
        data.update(username=username, password=password)
    if not key:
        raise ValueError("需要填写后台应用 AppKey")
    if args.env_file:
        values = {"OGE_APP_KEY": key, "OGE_SESSION_TOKEN": "", "OGE_YUELAI_LIVE_ENABLED": "1",
                  "OGE_ACCOUNT_USERNAME": data.get("username", ""),
                  "OGE_ACCOUNT_PASSWORD": data.get("password", ""),
                  "OGE_REFRESH_TOKEN": data.get("refresh_token", ""),
                  "OGE_OAUTH_CLIENT_ID": data["client_id"], "OGE_OAUTH_CLIENT_SECRET": data["client_secret"]}
        save_env(args.env_file, values)
        print("已写入部署私有配置。重新启动应用后生效；未提交遥感计算。")
    else:
        if previous.get("refresh_token") and not args.refresh_token:
            # Repair/add owner fields without losing a completed initial grant.
            with _cache_lock(_cache_path(previous)):
                cached_path = _cache_path(previous)
                cached = private_json(cached_path) if cached_path.exists() else {}
                data["refresh_token"] = cached.get("refresh_token") or previous["refresh_token"]
                for flag in ("retry_after", "failure_code", "requires_initial_authorization"):
                    cached.pop(flag, None)
                guard = _cache_lock(_cache_path(data)) if _cache_path(data) != cached_path else nullcontext()
                with guard:
                    if cached:
                        write_private_json(_cache_path(data), cached)
                    write_private_json(path, data)
            print("已更新服务器私有凭据，并保留现有访问令牌和刷新授权。")
        else:
            write_private_json(path, data)
        print("已保存部署者的私有授权配置。普通用户无需配置 OGE。")


def _show_image(path: Path) -> None:
    # Called only by the operator's interactive CLI, never by the web/worker.
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    elif os.name == "nt":
        os.startfile(path)
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


def authorize(args) -> None:
    settings = _settings()
    if not settings.get("username") or not settings.get("password"):
        if settings.get("refresh_token"):
            print("已有刷新授权，可直接运行 check --renew 检查续期。")
            return
        raise ValueError("请先运行 configure 保存部署者初始授权账号")
    try:
        with requests.get(f"{OGE_ORIGIN}/api/user/captcha/image", timeout=(8, 20),
                          allow_redirects=False) as response:
            if response.status_code != 200 or len(response.content) > 128*1024:
                raise ValueError("无法获取平台初始授权验证码")
            payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict) or not data.get("captchaId") or not isinstance(data.get("captcha"), str):
            raise ValueError("平台未返回初始授权验证码")
        encoded = data["captcha"].split(",", 1)[-1]
        picture = base64.b64decode(encoded, validate=True)
    except (requests.RequestException, ValueError):
        raise ValueError("无法获取平台初始授权验证码，请稍后重试") from None
    suffix = ".png" if picture.startswith(b"\x89PNG") else ".jpg"
    target = Path.home()/".config/oge-main"/("initial-authorization-captcha"+suffix)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(target, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(picture)
    try:
        print(f"这是部署者的一次初始授权。验证码图片：{target}")
        if not args.no_open:
            try:
                _show_image(target)
            except OSError:
                print("请手动打开上面的图片文件。")
        code = input("请手动输入图片中的验证码（不会自动识别或重试）: ").strip()
        if not code:
            raise ValueError("未输入验证码，未提交登录请求")
        authorize_initial(data["captchaId"], code)
    finally:
        target.unlink(missing_ok=True)
    print("初始授权已完成，部署者授权已保存在服务器私有配置中。")


def export_env(args) -> None:
    settings = _settings()
    path = _cache_path(settings)
    with _cache_lock(path):
        cached = private_json(path) if path.exists() else {}
        refresh = cached.get("refresh_token") or settings.get("refresh_token")
    if not refresh:
        raise ValueError("请先完成初始授权，再导出服务器配置")
    save_env(args.env_file, {"OGE_APP_KEY": settings["app_key"], "OGE_SESSION_TOKEN": "",
                           "OGE_ACCOUNT_USERNAME": settings.get("username", ""), "OGE_ACCOUNT_PASSWORD": settings.get("password", ""),
                           "OGE_REFRESH_TOKEN": refresh, "OGE_YUELAI_LIVE_ENABLED": "1",
                           "OGE_OAUTH_CLIENT_ID": settings["client_id"], "OGE_OAUTH_CLIENT_SECRET": settings["client_secret"]})
    print("已将部署者授权导出到服务器私有环境文件。")


def check(args) -> None:
    credentials = load_server_credentials(force_renew=args.renew)
    # Read identity only. No algorithm/job submission.
    try:
        with requests.get(f"{OGE_ORIGIN}/api/user/sysUser/getUser", headers=credentials.headers,
                          timeout=(8, 20), allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError("平台身份只读检查未通过")
            payload = response.json()
        if (not isinstance(payload, dict) or str(payload.get("code")) not in {"0", "200", "20000"}
                or not isinstance(payload.get("data"), dict) or not payload["data"]):
            raise ValueError("平台身份只读检查未通过")
    except (requests.RequestException, ValueError):
        raise ValueError("平台身份只读检查未通过；没有提交遥感计算") from None
    print(json.dumps({"server_authorization": "ready", "identity_query": "passed",
                      "renew_requested": args.renew, "expires_at": token_expiry(credentials.token),
                      "oge_jobs_submitted": 0}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="仅供平台部署维护人员使用")
    sub = parser.add_subparsers(dest="command", required=True)
    cfg = sub.add_parser("configure")
    cfg.add_argument("--env-file", type=Path)
    cfg.add_argument("--refresh-token", action="store_true")
    initial = sub.add_parser("authorize")
    initial.add_argument("--no-open", action="store_true")
    export = sub.add_parser("export-env")
    export.add_argument("--env-file", type=Path, required=True)
    chk = sub.add_parser("check")
    chk.add_argument("--renew", action="store_true")
    args = parser.parse_args()
    try:
        {"configure": configure, "authorize": authorize, "export-env": export_env, "check": check}[args.command](args)
    except (OgeStatsError, ValueError, OSError) as error:
        # These errors are locally authored and do not contain the upstream payload.
        parser.exit(1, str(error)+"\n")


if __name__ == "__main__":
    main()
