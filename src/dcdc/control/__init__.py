"""Small-signal loop models, one per control scheme. Each returns the complex loop gain T(f) (T > 0 at DC is
negative feedback) and the model's parameters, plus rows for the equations table.

pcm_internal  LM61460 workbook model (buck, internal compensation), kept for fidelity to TI's tool
pcm           current-mode model for buck, boost and inverting buck-boost, internal or external compensation
"""
from __future__ import annotations

from . import pcm, pcm_internal

MODELS = {"pcm_internal": pcm_internal, "pcm": pcm}


def loop(control: str, p: dict, feat: dict, vin: float, fsw: float, f, topo: str = "buck"):
    if control == "pcm_internal":
        return pcm_internal.loop(p, vin, fsw, f)
    if control == "pcm":
        return pcm.loop(p, feat, vin, fsw, f, topo)
    raise ValueError(f"unknown control scheme {control!r}")
