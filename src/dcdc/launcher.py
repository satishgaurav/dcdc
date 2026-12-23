"""Start dcdc in the browser:  dcdc

Uses the dcdc server already running on the port, or starts one in the background, then opens the web app.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

from .server.app import PORT


def _get(url: str, timeout: float = 1.0) -> bytes | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 - a local http URL
            return r.read()
    except (urllib.error.URLError, OSError):
        return None


def server_running(base: str) -> bool:
    body = _get(base + "/api/health")
    try:
        return bool(body) and json.loads(body).get("ok") is True
    except ValueError:
        return False


def start_server(host: str, port: int, base: str) -> bool:
    """Start ``dcdc-web`` detached (it outlives this command) and wait until it answers."""
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen([sys.executable, "-m", "dcdc.server.app", "--host", host, "--port", str(port)], **kw)
    for _ in range(100):
        if server_running(base):
            return True
        time.sleep(0.1)
    return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-browser", action="store_true", help="print the link instead of opening it")
    ns = ap.parse_args(argv)
    base = f"http://{ns.host}:{ns.port}"
    if not server_running(base) and not start_server(ns.host, ns.port, base):
        print(f"error: the dcdc server did not start on {base} (is the port taken?)", file=sys.stderr)
        return 1
    if b"<html" not in (_get(base + "/", 5) or b"").lower():
        print(f"warning: {base} serves no web UI - build it first:  cd web && vp build", file=sys.stderr)
    print(f"dcdc: {base}/")
    if not ns.no_browser:
        webbrowser.open(base + "/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
