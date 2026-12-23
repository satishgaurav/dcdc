"""Device presets: one JSON file per part in presets/, naming its topology, control scheme and constants."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .topology import TOPOLOGIES

PRESET_DIR = Path(__file__).parent / "presets"


@lru_cache(maxsize=None)
def _load_all() -> dict[str, dict]:
    out = {}
    for f in sorted(PRESET_DIR.glob("*.json")):
        p = json.loads(f.read_text(encoding="utf-8"))
        out[p["id"]] = p
    return out


def presets() -> dict[str, dict]:
    return _load_all()


def preset(pid: str) -> dict:
    try:
        return _load_all()[pid]
    except KeyError:
        raise KeyError(f"no preset named {pid!r}") from None


def defaults(pid: str) -> dict:
    """Every parameter of a fresh design: the preset's device constants and its example design."""
    p = preset(pid)
    return {**p["device"], **p["defaults"]}


def summary(p: dict) -> dict:
    out = {k: p[k] for k in ("id", "name", "vendor", "title", "topology", "control", "source", "notes")}
    comp = p["features"].get("comp", "internal" if p["control"] == "pcm_internal" else "external")
    out["comp"] = comp
    out["topologyLabel"] = TOPOLOGIES.get(p["topology"], p["topology"])
    out["generic"] = bool(p.get("generic"))
    return out
