"""Builds the application and starts the server."""
from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request, Response
from starlette.exceptions import HTTPException

from app.api import json_response, router
from app.errors import ApiError
from app.service import Service
from app.storage import Store, encode_json

DEFAULT_PORT = 8080
DEFAULT_DATA_DIR = "/data"
ROUTING_ERROR_CODES = {404: "not_found", 405: "method_not_allowed"}

logger = logging.getLogger("exposure")


def create_app(data_dir: Path) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.service = Service(Store(data_dir / "exposure.db"))
        yield
        app.state.service.close()

    app = FastAPI(lifespan=lifespan, openapi_url=None, redirect_slashes=False)
    app.include_router(router)
    app.add_exception_handler(ApiError, _refused)
    app.add_exception_handler(HTTPException, _not_routed)
    app.add_exception_handler(Exception, _failed)
    _mount_ui(app)
    return app


def _mount_ui(app: FastAPI) -> None:
    """Mount the operations console when this build contains it."""
    try:
        from app.ui_routes import register_ui
    except ModuleNotFoundError as exc:
        if exc.name != "app.ui_routes":
            raise
        return
    register_ui(app)


def _error_response(error: ApiError) -> Response:
    return json_response(encode_json(error.payload), error.status)


async def _refused(_request: Request, exc: ApiError) -> Response:
    return _error_response(exc)


async def _not_routed(_request: Request, exc: HTTPException) -> Response:
    code = ROUTING_ERROR_CODES.get(exc.status_code, "bad_request")
    return _error_response(ApiError(exc.status_code, code, str(exc.detail)))


async def _failed(request: Request, exc: Exception) -> Response:
    logger.error("%s %s failed", request.method, request.url.path, exc_info=exc)
    return _error_response(ApiError(500, "internal_error", "the request could not be completed"))


def main() -> None:
    uvicorn.run(
        create_app(Path(os.environ.get("DATA_DIR", DEFAULT_DATA_DIR))),
        host="0.0.0.0",
        port=int(os.environ.get("PORT", DEFAULT_PORT)),
        access_log=False,
    )


if __name__ == "__main__":
    main()
