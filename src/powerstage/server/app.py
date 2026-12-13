"""PowerStage web API: the design engine over HTTP, for the web UI in web/.

The UI keeps the design (a preset id and its parameters) and sends it here on every change; the server holds
no state.

    powerstage-web                 # http://127.0.0.1:8766 - also serves the built UI (web/dist) if present
    powerstage-web --host 0.0.0.0 --port 8080

Environment: POWERSTAGE_WEB_DIST (built UI folder).
"""
from __future__ import annotations

import argparse
import os
import platform
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import __version__
from .. import service
from ..analysis import SCALARS
from ..fields import FIELDS
from ..library import load as load_library
from ..presets import defaults, presets, summary

TOOL_DIR = Path(__file__).resolve().parents[3]
WEB_DIST = os.environ.get("POWERSTAGE_WEB_DIST") or str(TOOL_DIR / "web" / "dist")
PORT = 8766


class SweepIn(BaseModel):
    design: dict
    key: str
    start: float
    stop: float
    n: int = 25
    log: bool = False


class McIn(BaseModel):
    design: dict
    n: int = 200
    seed: int = 1


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except service.ServiceError as exc:  # 422 with a message, and the input to point at when there is one
        raise HTTPException(422, exc.detail) from exc


def create_app(web_dist: str | None = WEB_DIST) -> FastAPI:
    app = FastAPI(title="PowerStage", version=__version__)

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    @app.get("/api/about")
    def about() -> dict:
        return {"version": __version__, "python": platform.python_version()}

    @app.get("/api/presets")
    def list_presets() -> list[dict]:
        return [{**summary(p), "defaults": defaults(p["id"])} for p in presets().values()]

    @app.get("/api/meta")
    def meta() -> dict:
        return {"fields": FIELDS, "scalars": {k: {"label": v[0], "unit": v[1]} for k, v in SCALARS.items()}}

    @app.get("/api/library")
    def library() -> dict:
        return load_library()

    @app.get("/api/engine")
    def engine_info() -> dict:
        """Where the browser gets this server's engine to run it locally (see web/src/engine.worker.ts)."""
        _, digest = service.engine_bundle()
        return {"version": __version__, "bundle": f"api/engine.zip?h={digest}"}

    @app.get("/api/engine.zip")
    def engine_zip(request: Request) -> Response:
        data, digest = service.engine_bundle()
        etag = f'"{digest}"'
        headers = {"ETag": etag, "Cache-Control": "no-cache"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        # the hashed URL from /api/engine never changes content, so it may be kept for good
        if request.query_params.get("h") == digest:
            headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return Response(data, media_type="application/zip", headers=headers)

    @app.post("/api/analyze")
    def run_analyze(design: dict) -> dict:
        return _run(service.run_analyze, design)

    @app.post("/api/sweep")
    def run_sweep(body: SweepIn) -> dict:
        return _run(service.run_sweep, body.design, body.key, body.start, body.stop, body.n, body.log)

    @app.post("/api/montecarlo")
    def run_mc(body: McIn) -> dict:
        return _run(service.run_monte_carlo, body.design, body.n, body.seed)

    if web_dist and os.path.isfile(os.path.join(web_dist, "index.html")):
        app.mount("/assets", StaticFiles(directory=os.path.join(web_dist, "assets")), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            full = os.path.realpath(os.path.join(web_dist, path))
            if path and full.startswith(os.path.realpath(web_dist) + os.sep) and os.path.isfile(full):
                return FileResponse(full)
            return FileResponse(os.path.join(web_dist, "index.html"))
    return app


app = create_app()


def main(argv=None) -> int:
    import uvicorn
    ap = argparse.ArgumentParser(description="PowerStage web server (API + built UI).")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    ns = ap.parse_args(argv)
    uvicorn.run("powerstage.server.app:app", host=ns.host, port=ns.port, reload=ns.reload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
