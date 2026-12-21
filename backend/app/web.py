"""Explicit SPA routes keep unknown API paths and private files inaccessible."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def mount_ui(app: FastAPI, dist: Path) -> None:
    def serve_page():
        return FileResponse(dist / "index.html")

    for page in ("", "register", "iris-enrollment", "duplicate-review", "overview",
                 "records", "analytics", "audit", "officers", "settings", "demo", "pipeline"):
        app.add_api_route("/" + page, serve_page, methods=["GET"], include_in_schema=False)

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(dist / "favicon.svg")

    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
