"""Headless design check:  dcdc-cli [design.json] [--preset ID] [--set key=value ...]

Prints the checks, the key results and the bill of materials. A design file is the JSON the web app saves:
{"preset": "lm61460", "params": {...}}.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from .analysis import analyze
from .presets import presets

MARK = {"ok": "ok  ", "warn": "WARN", "bad": "FAIL"}


def plain(s: str) -> str:
    return re.sub(r"[_^]\{([^}]*)\}", r"\1", s)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("file", nargs="?", help="design JSON saved by the web app")
    ap.add_argument("--preset", choices=sorted(presets()), help="start from this preset's example design")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="override a parameter")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    ns = ap.parse_args(argv)
    design: dict = {"preset": ns.preset or "lm61460", "params": {}}
    if ns.file:
        with open(ns.file, encoding="utf-8") as fh:
            design = json.load(fh)
        if ns.preset:
            design["preset"] = ns.preset
    for kv in ns.set:
        k, _, v = kv.partition("=")
        design.setdefault("params", {})[k.strip()] = float(v)
    res = analyze(design)
    if ns.json:
        json.dump(res, sys.stdout)
        return 0
    print(f"{res['preset']['name']}: {res['preset']['title']}\n")
    for k in res["kpis"]:
        print(f"  {plain(k['label']):<16} {k['value']}")
    print("\nChecks")
    for c in res["checks"]:
        print(f"  [{MARK[c['status']]}] {plain(c['title'])}: {plain(c['detail'])}")
    print("\nBill of materials")
    for row in res["bom"]:
        print("  " + "  |  ".join(plain(x) for x in row if x))
    return 1 if any(c["status"] == "bad" for c in res["checks"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
