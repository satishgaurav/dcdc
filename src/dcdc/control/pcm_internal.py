"""Peak-current-mode buck with internal compensation, ported from TI's LM61460 Design Tool (Case sheets).

The loop gain is a product of first-order poles/zeros and the sampling double pole at fsw/2; magnitudes and the
phase convention (error-amp inversion counted as +180°) match the workbook.
"""
from __future__ import annotations

import math

import numpy as np

TAU = 2 * math.pi


def params(p: dict, vin: float, fsw: float) -> dict:
    vo, io = p["vout"], p["iout"]
    valley = vin > vo / (p["minOnValley"] * 1e-9) / fsw
    inv_ri = p["iRated"] / 6 * (p["invRiNorm"] * p["pkvy"] if valley else p["invRiNorm"])
    gmc = p["iRated"] * inv_ri
    isl = p["iRated"] * p["slope"]
    d = min(vo / vin, 0.999)
    rload = vo / io
    ccer = p["coCer"] * (1 - p["coCerDer"] / 100) * 1e-6
    cel = p["coEl"] * (1 - p["coElDer"] / 100) * 1e-6
    cout = ccer + cel
    esr = p["esr"] * 1e-3
    rc, cc, cp, ro = p["rc"] * 1e6, p["cc"] * 1e-12, p["cp"] * 1e-12, p["ro"] * 1e6
    kfb = p["vref"] / vo
    mc = 1 + isl * fsw * p["Lder"] * 1e-6 / ((1 - d) * vin)
    qden = mc * (1 - d) - 0.5
    z3 = 1 / (TAU * p["rfbt"] * 1e3 * p["cff"] * 1e-12) if p["cff"] > 0 else math.inf
    return {
        "valley": valley, "D": d, "Kfb": kfb, "mc": mc, "gmc": gmc, "isl": isl, "Rload": rload, "cout": cout,
        "Acs": rload * gmc, "Aea": p["gm"] * 1e-6 * ro,
        "p1": 1 / (TAU * cout * rload), "dp3": fsw / 2, "Q3": 1 / (math.pi * qden) if qden > 0 else math.nan,
        "z4": 1 / (TAU * cel * esr) if cel > 0 and esr > 0 else math.inf,
        "p7": cout / (TAU * ccer * cel * esr) if ccer > 0 and cel > 0 and esr > 0 else math.inf,
        "p2": 1 / (TAU * cc * (ro + rc)), "z2": 1 / (TAU * cc * rc), "p4": 1 / (TAU * cp * rc),
        "z3": z3, "p5": z3 / kfb,
        "p6": p["intPole"] * 1e3, "p8": p["p8"] * 1e3, "p9": p["p9"] * 1e3,
    }


def _lp(f, fp):
    return 1 / np.sqrt(1 + (f / fp) ** 2), -np.degrees(np.arctan(f / fp))


def _zr(f, fz):
    return np.sqrt(1 + (f / fz) ** 2), np.degrees(np.arctan(f / fz))


def loop(p: dict, vin: float, fsw: float, f: np.ndarray) -> tuple[np.ndarray, dict]:
    """Complex loop gain T(f) (error-amp inversion removed: T > 0 at DC means negative feedback) and the model."""
    m = params(p, vin, fsw)
    a = f / m["dp3"] / m["Q3"]
    b = 1 - (f / m["dp3"]) ** 2
    u = (1 / np.sqrt(a * a + b * b), np.degrees(np.arctan2(b, a)) - 90)  # Excel ATAN2(x, y) argument order
    plant = [_lp(f, m["p1"]), u, _zr(f, m["z4"]), _lp(f, m["p7"])]
    comp = [_lp(f, m["p2"]), _zr(f, m["z2"]), _lp(f, m["p4"]), _lp(f, m["p5"]), _zr(f, m["z3"]),
            _lp(f, m["p6"]), _lp(f, m["p8"]), _lp(f, m["p9"])]
    mag = np.full_like(f, m["Acs"] * m["Kfb"] * m["Aea"], dtype=float)
    ph = np.zeros_like(f, dtype=float)
    for g, phi in plant + comp:
        mag = mag * g
        ph = ph + phi
    return mag * np.exp(1j * np.radians(ph)), m


def equations(m: dict, fk) -> list[list[str]]:
    """Rows of (term, formula, value) for the model-equations table."""
    def db(x):
        return f"{20 * math.log10(x):.1f} dB"
    return [
        ["Duty cycle", "D = V_{OUT} / V_{IN}", f"{m['D'] * 100:.1f} %"],
        ["Load resistance", "R_{LOAD} = V_{OUT} / I_{OUT}", f"{m['Rload']:.3f} Ω"],
        ["Current-sense transconductance",
         "g_{mc} = I_{rated}^{2}/6 × 1/R_{i,norm}" + (" × peak/valley ratio" if m["valley"] else ""),
         f"{m['gmc']:.2f} S"],
        ["Modulator gain", "A_{CS} = R_{LOAD} · g_{mc}", f"{m['Acs']:.2f} ({db(m['Acs'])})"],
        ["Feedback gain", "K_{FB} = V_{REF} / V_{OUT}", f"{m['Kfb']:.3f} ({db(m['Kfb'])})"],
        ["Error amp DC gain", "A_{EA} = g_{m} · R_{O}", f"{m['Aea']:.0f} ({db(m['Aea'])})"],
        ["Output pole p1", "1 / (2π · C_{OUT} · R_{LOAD})", fk(m["p1"])],
        ["Slope compensation factor", "m_{c} = 1 + I_{SL} · f_{SW} · L / ((1 − D) · V_{IN})", f"{m['mc']:.3f}"],
        ["Sampling double pole dp3", "f_{SW} / 2", fk(m["dp3"])],
        ["Sampling pole Q", "Q_{3} = 1 / (π · (m_{c}(1 − D) − 0.5))",
         f"{m['Q3']:.3f}" if math.isfinite(m["Q3"]) else "unstable"],
        ["Electrolytic ESR zero z4", "1 / (2π · C_{el} · ESR)", fk(m["z4"])],
        ["ESR pole p7", "C_{OUT} / (2π · C_{cer} · C_{el} · ESR)", fk(m["p7"])],
        ["Error amp pole p2", "1 / (2π · C_{C} · (R_{O} + R_{C}))", f"{m['p2']:.2f} Hz"],
        ["Error amp zero z2", "1 / (2π · C_{C} · R_{C})", fk(m["z2"])],
        ["Error amp HF pole p4", "1 / (2π · C_{P} · R_{C})", fk(m["p4"])],
        ["Feedforward zero z3", "1 / (2π · R_{FBT} · C_{FF})", fk(m["z3"])],
        ["Feedforward pole p5", "z3 / K_{FB}", fk(m["p5"])],
        ["Internal poles p6, p8, p9", "device constants", f"{fk(m['p6'])}, {fk(m['p8'])}, {fk(m['p9'])}"],
    ]


EXPRESSION = ("T(f) = K_{FB} · A_{EA} · A_{CS} · [p1 · dp3(Q_{3}) · z4 · p7] · [p2 · z2 · p4 · z3 · p5 · p6 · p8 · p9]. "
              "A pole is 1/(1 + jf/f_{p}), a zero is (1 + jf/f_{z}); dp3 is a double pole at f_{SW}/2 with quality "
              "factor Q_{3}. The error amplifier adds 180°.")
