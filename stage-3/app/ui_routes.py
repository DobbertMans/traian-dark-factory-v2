"""Browser console routes: ``GET /dashboard`` (the required operations page),
``/ui`` (the same page) and its assets under ``/ui/static/*``.

The console is a pure client of the public HTTP API; nothing here reads service
state or touches authentication.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Everything the page loads is bundled in the image: no inline or remote assets.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def register_ui(app: FastAPI) -> None:
    """Mount the operations console on ``app``."""

    async def console() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers=SECURITY_HEADERS)

    for path in ("/dashboard", "/ui"):
        app.add_api_route(path, console, methods=["GET"], include_in_schema=False)
    app.mount("/ui/static", StaticFiles(directory=STATIC_DIR), name="ui-static")
