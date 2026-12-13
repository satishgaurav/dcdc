"""The engine's request/response layer, shared by the HTTP server and the in-browser engine.

The web UI can run the engine in two places: on the server (``server/app.py`` over HTTP) or in the browser
(Pyodide in a Web Worker, see ``web/src/engine.worker.ts``). Both go through ``call``, so a design gets the
same result and the same error either way. This module imports nothing beyond the engine and numpy.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from functools import lru_cache
from pathlib import Path

from .analysis import InputError, analyze
from .studies import monte_carlo, sweep

PACKAGE_DIR = Path(__file__).resolve().parent
# the server, launcher and CLI need FastAPI / a terminal; the browser needs only the engine
_NOT_IN_BUNDLE = {"server", "launcher.py", "cli.py", "__main__.py", "__pycache__"}


class ServiceError(Exception):
    """A design the engine cannot analyse: HTTP 422, with the input to point at when there is one."""

    def __init__(self, detail: str | dict):
        super().__init__(detail if isinstance(detail, str) else detail.get("message", ""))
        self.detail = detail


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except InputError as exc:  # a named field the UI can point at
        raise ServiceError({"message": str(exc), "field": exc.key}) from exc
    except KeyError as exc:
        raise ServiceError(str(exc).strip("'\"")) from exc
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        raise ServiceError(f"cannot analyse this design: {exc}") from exc


def run_analyze(design: dict) -> dict:
    return _run(analyze, design)


def run_sweep(design: dict, key: str, start: float, stop: float, n: int = 25, log: bool = False) -> dict:
    return _run(sweep, design, key, start, stop, n, log)


def run_monte_carlo(design: dict, n: int = 200, seed: int = 1) -> dict:
    return _run(monte_carlo, design, n, seed)


def call(op: str, body: dict) -> dict:
    """One API operation by name, with the JSON body the HTTP route takes."""
    if op == "analyze":
        return run_analyze(body)
    if op == "sweep":
        return run_sweep(body["design"], body["key"], float(body["start"]), float(body["stop"]),
                         int(body.get("n", 25)), bool(body.get("log", False)))
    if op == "montecarlo":
        return run_monte_carlo(body["design"], int(body.get("n", 200)), int(body.get("seed", 1)))
    raise ValueError(f"unknown operation {op!r}")


def call_json(op: str, body_json: str) -> str:
    """``call`` for the browser: JSON in, ``{"status": 200|422, "body": ...}`` out (FastAPI's shape for errors)."""
    try:
        out = {"status": 200, "body": call(op, json.loads(body_json))}
    except ServiceError as exc:
        out = {"status": 422, "body": {"detail": exc.detail}}
    # NaN/inf are not JSON; the server would refuse them too, so let the caller fall back to it
    return json.dumps(out, allow_nan=False, separators=(",", ":"))


@lru_cache(maxsize=1)
def engine_bundle() -> tuple[bytes, str]:
    """The engine as a zip (``powerstage/...``, no server or CLI) for the browser, and its content hash."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(PACKAGE_DIR.rglob("*")):
            rel = path.relative_to(PACKAGE_DIR)
            if path.is_dir() or rel.parts[0] in _NOT_IN_BUNDLE or "__pycache__" in rel.parts:
                continue
            if path.suffix not in {".py", ".json"}:
                continue
            info = zipfile.ZipInfo(str(Path("powerstage") / rel), date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest()[:16]
