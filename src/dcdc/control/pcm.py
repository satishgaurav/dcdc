"""Peak-current-mode loop for buck, boost and inverting buck-boost, with a g_m error amplifier.

Power stage (Ridley's model, simplified, as in TI's current-mode application notes):
    buck   G_ps = g_m,ps · R_L                     · (1 + s/ω_esr)               / (1 + s/ω_p) · H_s
    boost  G_ps = g_m,ps · R_L (1 − D) / 2         · (1 + s/ω_esr)(1 − s/ω_rhp) / (1 + s/ω_p) · H_s
    IBB    G_ps = g_m,ps · R_L (1 − D) / (1 + D)   · (1 + s/ω_esr)(1 − s/ω_rhp) / (1 + s/ω_p) · H_s
with ω_p = 1/(R_L C), 2/(R_L C) and (1 + D)/(R_L C), and ω_rhp = R_L(1 − D)²/L (boost), R_L(1 − D)²/(D L) (IBB).
H_s is the sampling double pole at fsw/2; it is left out when the preset has no slope-compensation value.

Compensation: an external network on COMP (R3 + C1, optional C2) or the device's internal one (R_C + C_C, C_P),
driven by g_m into R_O. The feedback divider includes an optional C_FF across the top resistor.
"""
from __future__ import annotations

import math

import numpy as np

from ..topology import duty, op_point

TAU = 2 * math.pi


def down_slope(p: dict, feat: dict, topo: str, vin: float) -> float:
    """Inductor current down-slope m2 in A/s."""
    vd = p.get("vd", 0.0) if feat.get("rectifier") == "diode" else 0.0
    v = {"buck": p["vout"], "boost": p["vout"] + vd - vin, "ibb": p["vout"] + vd}[topo]
    return max(v, 0.0) / (p["Lder"] * 1e-6)


def slope(p: dict, feat: dict, fsw: float, topo: str = "buck", vin: float | None = None) -> float | None:
    """External slope compensation in A/s, or None when the preset gives no value."""
    if feat.get("slope_ratio") and vin is not None:  # generic: a fraction k of the down-slope
        return p["seK"] * down_slope(p, feat, topo, vin)
    sc = feat.get("slope_comp")
    if sc and "rsc" in p:  # TPS7H4003: R_SC sets SC (datasheet Eq. 11, SC in A/µs, fsw in kHz)
        den = p["rsc"] + sc["c"] - sc["a"] / (fsw / 1e3)
        return sc["b"] / den * 1e6 if den > 0 else math.inf
    if feat.get("slope_internal"):  # LM61460: I_SL = slope · I_rated added each period
        return p["slope"] * p["iRated"] * fsw
    return None


def gmps(p: dict, feat: dict) -> float:
    if feat.get("comp") == "internal":  # LM61460 workbook: g_mc = I_rated²/6 · 1/R_i,norm
        return p["iRated"] ** 2 / 6 * p["invRiNorm"]
    return p["gmps"]


def params(p: dict, feat: dict, topo: str, vin: float, fsw: float) -> dict:
    vo, io = p["vout"], p["iout"]
    d = duty(topo, p, feat, vin)
    rl = vo / io
    ccer = p["coCer"] * (1 - p["coCerDer"] / 100) * 1e-6
    cel = p["coEl"] * (1 - p["coElDer"] / 100) * 1e-6
    cout = ccer + cel
    esr = p["esr"] * 1e-3
    L = p["Lder"] * 1e-6
    op = op_point(topo, p, feat, vin, fsw)
    se = slope(p, feat, fsw, topo, vin)
    sn = op["sn"]
    mc = 1 + se / sn if se is not None and sn > 0 else math.nan
    qden = mc * (1 - d) - 0.5 if se is not None else math.nan
    g = gmps(p, feat)
    if topo == "buck":
        k, wp, wrhp = g * rl, 1 / (rl * cout), math.inf
        if se is not None and qden > 0:  # Ridley's correction of the modulator pole
            wp += qden / (fsw * L * cout)
    elif topo == "boost":
        k, wp, wrhp = g * rl * (1 - d) / 2, 2 / (rl * cout), rl * (1 - d) ** 2 / L
    else:
        k, wp, wrhp = g * rl * (1 - d) / (1 + d), (1 + d) / (rl * cout), rl * (1 - d) ** 2 / (d * L)
    internal = feat.get("comp") == "internal"
    return {
        "topo": topo, "D": d, "Rload": rl, "cout": cout, "cel": cel, "esr": esr, "L": L, "se": se, "sn": sn,
        "mc": mc, "Q": 1 / (math.pi * qden) if se is not None and qden > 0 else (math.nan if se is not None else None),
        "fn": fsw / 2, "fp": wp / TAU, "frhp": wrhp / TAU, "k": k, "gmps": g,
        "fz_esr": 1 / (TAU * cel * esr) if cel > 0 and esr > 0 else math.inf,
        "internal": internal,
        "gmea": (p["gm"] if internal else p["gmea"]) * 1e-6,
        "roea": (p["ro"] if internal else p["roea"]) * 1e6,
        "coea": 0.0 if internal else p["coea"] * 1e-12,
        "r3": p["rc"] * 1e6 if internal else p["r3"] * 1e3,
        "c1": p["cc"] * 1e-12 if internal else p["c1"] * 1e-9,
        "c2": p["cp"] * 1e-12 if internal else p["c2"] * 1e-12,
        "poles": [p["intPole"] * 1e3, p["p8"] * 1e3, p["p9"] * 1e3] if internal else [],
        "Kfb": p["vref"] / vo, "rtop": p["rfbt"] * 1e3, "rbot": p["rfbb"] * 1e3, "cff": p["cff"] * 1e-12,
    }


def power_stage(m: dict, f: np.ndarray) -> np.ndarray:
    s = 1j * TAU * f
    g = m["k"] * (1 + s / (TAU * m["fz_esr"])) * (1 - s / (TAU * m["frhp"])) / (1 + s / (TAU * m["fp"]))
    if m["Q"] is not None:
        q = m["Q"] if math.isfinite(m["Q"]) else 1e6  # an unstable inner loop shows up as a sharp resonance
        wn = TAU * m["fn"]
        g = g / (1 + s / (wn * q) + (s / wn) ** 2)
    return g


def loop(p: dict, feat: dict, vin: float, fsw: float, f: np.ndarray, topo: str = "buck") -> tuple[np.ndarray, dict]:
    m = params(p, feat, topo, vin, fsw)
    s = 1j * TAU * f
    y = 1 / m["roea"] + s * m["coea"] + 1 / (m["r3"] + 1 / (s * m["c1"])) + s * m["c2"]
    gea = m["gmea"] / y
    for fp in m["poles"]:
        gea = gea / (1 + s / (TAU * fp))
    ztop = m["rtop"] / (1 + s * m["rtop"] * m["cff"])
    kfb = m["rbot"] / (m["rbot"] + ztop)
    m["fz_comp"] = 1 / (TAU * m["r3"] * m["c1"])
    m["fp_comp"] = 1 / (TAU * m["r3"] * m["c2"]) if m["c2"] > 0 else math.inf
    m["fp_ea"] = 1 / (TAU * m["roea"] * m["c1"])
    return kfb * gea * power_stage(m, f), m


def compensation(p: dict, feat: dict, topo: str, vin: float, fsw: float) -> dict:
    """External R3, C1, C2 for the target crossover.

    Buck (TPS7H4003-SEP datasheet Eq. 19, 21, 22): R3 = 2π f_co V_OUT C_OUT / (g_m,ea V_REF g_m,ps), C1 = C_OUT R_L / R3.
    Boost and IBB (TPS55340 datasheet Eq. 38, 39): R3 sets the compensation gain to the reciprocal of the power-stage
    gain at f_co (from the model), C1 puts the zero at f_co / 10. C2 cancels the ESR zero in both cases."""
    m = params(p, feat, topo, vin, fsw)
    fco = p["fco"] * 1e3
    if topo == "buck":
        r3 = TAU * fco * p["vout"] * m["cout"] / (m["gmea"] * p["vref"] * m["gmps"])
        c1 = m["cout"] * m["Rload"] / r3
    else:
        gps = abs(power_stage(m, np.array([fco]))[0])
        r3 = 1 / (m["gmea"] * m["Kfb"] * gps)
        c1 = 1 / (TAU * r3 * fco / 10)
    c2 = m["cout"] * m["esr"] / r3 if m["cel"] > 0 and m["esr"] > 0 else 0.0
    return {"r3": r3 / 1e3, "c1": c1 * 1e9, "c2": c2 * 1e12, "fp_mod": m["fp"], "frhp": m["frhp"]}


def equations(m: dict, fk) -> list[list[str]]:
    topo = m["topo"]
    dc = {"buck": "g_{m,ps} · R_{L}", "boost": "g_{m,ps} · R_{L} (1 − D) / 2",
          "ibb": "g_{m,ps} · R_{L} (1 − D) / (1 + D)"}[topo]
    pole = {"buck": "1 / (2π C_{OUT} R_{L})" + (" + (m_{c}(1 − D) − 0.5)/(2π f_{SW} L C_{OUT})" if m["Q"] is not None else ""),
            "boost": "2 / (2π R_{L} C_{OUT})", "ibb": "(1 + D) / (2π R_{L} C_{OUT})"}[topo]
    k = m["k"]
    rows = [
        ["Duty cycle", "D", f"{m['D'] * 100:.1f} %"],
        ["Load resistance", "R_{L} = V_{OUT} / I_{OUT}", f"{m['Rload']:.4g} Ω"],
        ["Current-sense gain", "g_{m,ps}" + (" = I_{rated}^{2}/6 × 1/R_{i,norm}" if m["internal"] else ""), f"{m['gmps']:.4g} S"],
        ["Power-stage DC gain", dc, f"{k:.3g} ({20 * math.log10(k):.1f} dB)"],
        ["Feedback gain", "K_{FB} = V_{REF} / V_{OUT}", f"{m['Kfb']:.4g}"],
        ["Error amp DC gain", "g_{m} · R_{O}", f"{m['gmea'] * m['roea']:.0f}"],
        ["Modulator pole", pole, fk(m["fp"])],
    ]
    if topo != "buck":
        rows.append(["Right-half-plane zero", "R_{L}(1 − D)^{2} / (2π L)" if topo == "boost" else "R_{L}(1 − D)^{2} / (2π D L)",
                     fk(m["frhp"])])
    rows.append(["ESR zero", "1 / (2π · C_{el} · ESR)", fk(m["fz_esr"])])
    if m["Q"] is not None:
        rows += [
            ["Inductor on-slope", "S_{n}", f"{m['sn'] / 1e6:.3g} A/µs"],
            ["Slope compensation", "S_{e}", f"{m['se'] / 1e6:.3g} A/µs"],
            ["Slope factor", "m_{c} = 1 + S_{e} / S_{n}", f"{m['mc']:.3f}"],
            ["Sampling Q", "Q = 1 / (π · (m_{c}(1 − D) − 0.5))", f"{m['Q']:.3f}" if math.isfinite(m["Q"]) else "unstable"],
            ["Sampling double pole", "f_{SW} / 2", fk(m["fn"])],
        ]
    else:
        rows.append(["Sampling double pole", "not modelled: the datasheet gives no slope-compensation value", "—"])
    rows += [
        ["Error amp low-frequency pole", "1 / (2π · R_{O} · C1)", f"{m['fp_ea']:.3g} Hz"],
        ["Compensation zero", "1 / (2π · R3 · C1)", fk(m["fz_comp"])],
        ["Compensation HF pole", "1 / (2π · R3 · C2)", fk(m["fp_comp"])],
    ]
    if m["poles"]:
        rows.append(["Internal poles", "device constants", ", ".join(fk(x) for x in m["poles"])])
    return rows


EXPRESSION = ("T(s) = K_{FB}(s) · g_{m} · Z_{COMP}(s) · G_{ps}(s), with Z_{COMP} = R_{O} ∥ C_{O} ∥ (R3 + 1/sC1) ∥ 1/sC2 "
              "and G_{ps} the current-mode power stage of the topology (modulator pole, ESR zero, right-half-plane zero "
              "for boost and buck-boost, sampling double pole at f_{SW}/2). Phase is shown with the error-amplifier "
              "inversion as +180°.")
