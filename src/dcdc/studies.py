"""Studies that run the analysis many times: parameter sweeps and Monte Carlo tolerance analysis."""
from __future__ import annotations

import math
import random

import numpy as np

from .analysis import SCALARS, analyze
from .fields import FIELDS
from .presets import defaults, preset


def sweep(design: dict, key: str, start: float, stop: float, n: int = 25, log: bool = False) -> dict:
    """Every scalar result as ``key`` goes from start to stop."""
    if key not in FIELDS:
        raise KeyError(f"unknown parameter {key!r}")
    n = max(2, min(int(n), 60))
    xs = np.geomspace(start, stop, n) if log and start > 0 and stop > 0 else np.linspace(start, stop, n)
    base = dict(design.get("params") or {})
    rows = []
    for x in xs:
        try:
            res = analyze({**design, "params": {**base, key: float(x)}}, detail=False)
            rows.append(res["scalars"])
        except (ValueError, ZeroDivisionError, OverflowError):
            rows.append({k: None for k in SCALARS})
    return {"key": key, "x": [float(x) for x in xs],
            "series": {k: [r.get(k) for r in rows] for k in SCALARS},
            "labels": {k: {"label": v[0], "unit": v[1]} for k, v in SCALARS.items()}}


def monte_carlo(design: dict, n: int = 200, seed: int = 1) -> dict:
    """Sample each toleranced parameter uniformly within the preset's limits; report the spread of the results."""
    pid = design.get("preset", "lm61460")
    tol = preset(pid).get("tolerances", {})
    base = {**defaults(pid), **(design.get("params") or {})}
    rng = random.Random(seed)
    n = max(10, min(int(n), 1000))
    out = {k: [] for k in SCALARS}
    for _ in range(n):
        params = dict(base)
        for k, (lo, hi) in tol.items():
            if k in params:
                params[k] = base[k] * rng.uniform(lo, hi)
        try:
            s = analyze({"preset": pid, "params": params}, detail=False)["scalars"]
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
        for k in SCALARS:
            out[k].append(s.get(k))

    def stats(v: list) -> dict | None:
        a = np.array([x for x in v if x is not None and math.isfinite(x)], dtype=float)
        if not len(a):
            return None
        return {"min": float(a.min()), "p05": float(np.percentile(a, 5)), "mean": float(a.mean()),
                "p95": float(np.percentile(a, 95)), "max": float(a.max())}

    pm = np.array([x for x in out["pmMin"] if x is not None and math.isfinite(x)], dtype=float)
    hist = None
    if len(pm):
        edges = np.arange(math.floor(pm.min() / 2.5) * 2.5, math.ceil(pm.max() / 2.5) * 2.5 + 2.5, 2.5)
        if len(edges) < 2:
            edges = np.array([pm.min() - 1, pm.max() + 1])
        counts, edges = np.histogram(pm, bins=edges)
        hist = {"edges": [float(e) for e in edges], "counts": [int(c) for c in counts]}
    return {"n": n, "tolerances": tol, "stats": {k: stats(v) for k, v in out.items()},
            "labels": {k: {"label": v[0], "unit": v[1]} for k, v in SCALARS.items()},
            "pmHist": hist, "pmBelow45": float((pm < 45).mean()) if len(pm) else None}
