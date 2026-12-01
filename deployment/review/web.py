"""Same-origin review web application: built Vue, API and database readiness."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from oge_main.api.app import create_app
from oge_main.api.dependencies import database_session_factory
from oge_main.api.errors import ApiProblem

ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = ROOT / "static"
app = create_app()


@lru_cache(maxsize=1)
def migration_heads() -> set[str]:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return set(ScriptDirectory.from_config(config).get_heads())


@app.get("/readyz", include_in_schema=False)
def readiness() -> JSONResponse:
    try:
        with database_session_factory()() as session:
            connection = session.connection()
            connection.execute(text("SELECT PostGIS_Version()"))
            actual = set(MigrationContext.configure(connection).get_current_heads())
        ready = actual == migration_heads() and (STATIC_DIR / "index.html").is_file()
    except (ApiProblem, SQLAlchemyError):
        ready = False
    return JSONResponse({"status": "ready" if ready else "not_ready"}, status_code=200 if ready else 503)


class BundledAssets(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


app.mount("/assets", BundledAssets(directory=STATIC_DIR / "assets"), name="review-assets")


def serve_frontend() -> FileResponse:
    entry = STATIC_DIR / "index.html"
    if not entry.is_file():
        raise HTTPException(503, "frontend bundle is unavailable")
    return FileResponse(entry, headers={"Cache-Control": "no-cache"})


# Only the real Vue routes receive HTML. Unmatched API and asset URLs stay 404.
for route in ("/", "/tasks", "/resources", "/georeferencing", "/results"):
    app.add_api_route(route, serve_frontend, methods=["GET", "HEAD"], include_in_schema=False)
