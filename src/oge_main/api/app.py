"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute

from oge_main.api.dependencies import database_session_factory
from oge_main.api.errors import ApiProblem, install_exception_handlers
from oge_main.api.middleware import install_request_id_middleware
from oge_main.api.router import api_router
from oge_main.api.routes.yuelai_assessments import LIVE_OPERATION, _run_live
from oge_main.application.oge_recovery import OgeRecoveryWorker
from oge_main.infrastructure.oge_yuelai import live_enabled

API_PREFIX = "/api/v1"


def operation_id(route: APIRoute) -> str:
    tag = route.tags[0] if route.tags else "default"
    return f"{tag}-{route.name}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker = None
    if live_enabled():
        def recovery_factory():
            try:
                return database_session_factory()
            except ApiProblem as error:
                raise RuntimeError("OGE recovery database is not configured") from error

        worker = OgeRecoveryWorker(recovery_factory, _run_live, LIVE_OPERATION)
        worker.start()
    try:
        yield
    finally:
        if worker is not None:
            worker.stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title="禾灌智析业务API",
        lifespan=lifespan,
        version="1.0.0",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json",
        generate_unique_id_function=operation_id,
    )
    install_request_id_middleware(app)
    install_exception_handlers(app)
    app.include_router(api_router, prefix=API_PREFIX)
    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run("oge_main.api.app:app", host="127.0.0.1", port=8000, reload=False)
