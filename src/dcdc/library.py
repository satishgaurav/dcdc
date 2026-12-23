"""Parts library: inductors and capacitors with datasheet values, each entry naming its source.

Built-in parts live in library/*.json next to this file. Set DCDC_LIBRARY_DIR to a folder of your own
inductors.json / capacitors.json (same fields) to add parts; they are listed after the built-in ones.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

BUILTIN = Path(__file__).parent / "library"


def _read(folder: Path, name: str, origin: str) -> list[dict]:
    f = folder / name
    if not f.is_file():
        return []
    return [{**x, "origin": origin} for x in json.loads(f.read_text(encoding="utf-8"))]


def load() -> dict[str, list[dict]]:
    out = {"inductors": _read(BUILTIN, "inductors.json", "built-in"),
           "capacitors": _read(BUILTIN, "capacitors.json", "built-in")}
    extra = os.environ.get("DCDC_LIBRARY_DIR")
    if extra:
        for kind in out:
            out[kind] += _read(Path(extra), f"{kind}.json", "user")
    return out
