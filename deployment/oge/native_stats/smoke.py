"""Prepare local OGE credentials or run the real Jiangxia FastAPI route once."""

from __future__ import annotations

import getpass
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

CONFIG = Path.home() / ".config" / "oge-main" / "jiangxia-smoke.json"


def check_token(token: str) -> None:
    if token.startswith("apk."):
        raise SystemExit(
            "第二项看起来是 AppKey。请重新运行 configure，第二项粘贴 OGE 请求的 Authorization。"
        )
    if token.startswith("eyJ") and (
        len(token.split(".")) != 3 or not all(token.split("."))
    ):
        raise SystemExit(
            "OGE 登录令牌不完整（缺少 JWT 签名段）。请复制完整请求头值，未发送请求。"
        )


def configure(*, refresh_token: bool = False) -> None:
    if not sys.stdin.isatty():
        raise SystemExit("Open macOS Terminal and run this command there.")
    app_key = read_config()["app_key"] if refresh_token else getpass.getpass("OGE AppKey: ").strip()
    token = getpass.getpass("OGE Authorization (Bearer optional): ").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not app_key or not token or any(c.isspace() for c in app_key + token):
        raise SystemExit("Missing or malformed credentials. Nothing was written.")
    check_token(token)
    CONFIG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=".jiangxia-", dir=CONFIG.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump({"app_key": app_key, "token": token}, file)
        os.replace(name, CONFIG)
    finally:
        Path(name).unlink(missing_ok=True)
    print("本地鉴权已配置；未提交计算。")


def read_config() -> dict[str, str]:
    if not CONFIG.is_file() or CONFIG.is_symlink():
        raise SystemExit("No local credentials configured.")
    info = CONFIG.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
        raise SystemExit("The local credentials file must be owned by you and mode 0600.")
    try:
        credentials = json.loads(CONFIG.read_text(encoding="utf-8"))
        if not all(isinstance(credentials[key], str) and credentials[key] for key in ("app_key", "token")):
            raise ValueError("Missing required credential fields.")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit("Could not read local credentials.") from error
    return credentials


def run() -> None:
    credentials = read_config()
    os.environ["OGE_APP_KEY"] = credentials["app_key"]
    token = credentials["token"]
    check_token(token)
    from fastapi.testclient import TestClient

    from oge_main.api.app import create_app

    # Exercise the actual FastAPI route and its outbound HTTPS call, with no mocks.
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/oge/candidate-stats/jiangxia",
            headers={"Authorization": f"Bearer {token}"},
        )
    if response.is_success:
        data = response.json()
        print(
            json.dumps({key: data[key] for key in (
                "unit_id", "positive_pixels", "candidate_area_m2", "source", "mask_version"
            )})
        )
    else:
        error = response.json().get("error", {})
        print(f"HTTP {response.status_code}: {error.get('code', 'UNKNOWN_ERROR')}")
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1:] == ["configure"]:
        configure()
    elif sys.argv[1:] == ["refresh-token"]:
        configure(refresh_token=True)
    elif sys.argv[1:] == ["run"]:
        run()
    else:
        raise SystemExit("Usage: smoke.py configure | refresh-token | run")
