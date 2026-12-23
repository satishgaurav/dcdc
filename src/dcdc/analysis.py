"""Converter design analysis: from a preset and the user's parameters to every result the UI shows.

``analyze(design)`` returns the design steps (input fields and calculated rows with their formulas and status),
the checks, the loop for the three input-voltage cases, output impedance and load step, waveforms, losses,
efficiency and thermal curves (with R_DS(on) following the junction temperature), the frequency window, the
operating map and the bill of materials. Buck, boost and inverting buck-boost share this code; the
topology-specific currents live in topology.py.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import control, dynamics, eseries, topology as tp
from .control import pcm, pcm_internal
from .fields import FIELDS
from .presets import defaults, preset, summary

TAU = 2 * math.pi
CASES = ("min", "nom", "max")
ORDER = ("max", "nom", "min")  # three-value rows read V_IN max / nom / min
TA_EFF = 25.0  # ambient for the efficiency curves, as in datasheet plots


# -- formatting helpers ------------------------------------------------------------------------------

def fk(hz: float, d: int = 1) -> str:
    if hz is None or not math.isfinite(hz):
        return "none"
    if hz >= 1e6:
        return f"{hz / 1e6:.2f} MHz"
    if hz >= 1e3:
        return f"{hz / 1e3:.{d}f} kHz"
    return f"{hz:.1f} Hz"


def num(x: float) -> float | None:
    """JSON-safe float (None for NaN / inf), to 7 significant digits."""
    return float(f"{x:.7g}") if x is not None and math.isfinite(x) else None


def arr(a) -> list:
    return [num(float(v)) for v in a]


def ok(c: bool) -> str:
    return "ok" if c else "bad"


def inp(key: str) -> dict:
    return {"kind": "in", "key": key}


def out(label: str, value: Any, unit: str, d: int | list[int] = 2, fx: str = "", st: Any = None, hint: str = "",
        suggest: tuple[str, float] | tuple[str, float, str] | None = None) -> dict:
    """A calculated row. value is a number, a [calc, standard] pair (with suggest) or a three-case list."""
    if isinstance(value, (list, tuple)):
        v = [num(x) for x in value]
        kind = "pair" if suggest else "tri"
    else:
        v, kind = num(value), "out"
    row = {"kind": kind, "label": label, "value": v, "unit": unit, "d": d, "fx": fx, "hint": hint}
    if st is not None:
        row["status"] = st
    if suggest:
        row["suggest"] = {"key": suggest[0], "value": num(suggest[1])}
        if len(suggest) > 2:
            row["suggest"]["also"] = suggest[2]
    return row


# -- input validation -------------------------------------------------------------------------------

class InputError(ValueError):
    """A design parameter the analysis cannot use; names the field so the UI can point at it."""

    def __init__(self, key: str, message: str):
        super().__init__(message)
        self.key = key


def validate(p: dict, pre: dict) -> None:
    """Reject values that make the design meaningless (zero currents, inductance, frequency, ...) with a message
    that names the input, before any formula divides by them."""
    feat, topo = pre["features"], pre.get("topology", "buck")
    label = lambda k: FIELDS[k]["label"].replace("_{", "").replace("^{", "").replace("}", "")  # noqa: E731
    positive = ["vinMin", "vinNom", "vinMax", "vout", "iout", "L", "Lder", "kind", "ripPct", "dvPct"]
    if feat["rt"]["model"] == "direct":
        positive.append("fsw")
    elif feat["rt"]["model"] != "fixed":
        positive += ["fsw", "rt"]
    if not feat.get("vset"):
        positive += ["rfbt", "rfbb", "vref"]
    if feat.get("comp") == "external":
        positive += ["r3", "c1", "fco", "gmea", "gmps", "roea"]
    if topo != "buck":
        positive += ["etaEst", "fco"]
    if feat.get("slope_comp"):
        positive.append("rsc")
    for k in positive:
        if k in p and not (p[k] > 0):
            raise InputError(k, f"{label(k)} must be above 0")
    if p["coCer"] * (1 - p["coCerDer"] / 100) + p["coEl"] * (1 - p["coElDer"] / 100) <= 0:
        raise InputError("coCer", "the output needs some capacitance after derating")
    for k in ("coCerDer", "coElDer"):
        if not 0 <= p[k] < 100:
            raise InputError(k, f"{label(k)} must be from 0 to below 100 %")
    if not p["vinMin"] <= p["vinNom"] <= p["vinMax"]:
        raise InputError("vinNom", "input voltages must be in order: minimum ≤ nominal ≤ maximum")
    if topo == "boost" and p["vout"] <= p["vinMax"]:
        raise InputError("vout", "a boost output must be above the maximum input voltage")
    if not feat.get("vset") and topo != "ibb" and p["vout"] <= p.get("vref", 0):
        raise InputError("vout", f"output voltage must be above the {p['vref']:g} V reference")
    if feat.get("uvlo") and not (p.get("rent", 1) > 0 and p.get("renb", 1) > 0):
        raise InputError("renb", "the EN divider resistors must be above 0")


# -- frequency setting -------------------------------------------------------------------------------

def rt_to_fsw(feat: dict, rt_kohm: float) -> float:
    m = feat["rt"]
    if m["model"] == "inverse":  # fsw(kHz) = a / (RT(kΩ) + b)
        return m["a"] / (rt_kohm + m["b"]) * 1e3
    if m["model"] == "power":  # RT(kΩ) = a · fsw(kHz)^b
        return (rt_kohm / m["a"]) ** (1 / m["b"]) * 1e3
    raise ValueError(f"unknown RT model {m['model']!r}")


def fsw_to_rt(feat: dict, fsw_hz: float) -> float:
    m = feat["rt"]
    if m["model"] == "inverse":
        return m["a"] / (fsw_hz / 1e3) - m["b"]
    return m["a"] * (fsw_hz / 1e3) ** m["b"]


def rt_formula(feat: dict) -> tuple[str, str]:
    m = feat["rt"]
    if m["model"] == "inverse":
        return (f"R_{{T}}(kΩ) = {m['a']:g} / f_{{SW}}(kHz) − {m['b']:g}",
                f"f_{{SW}}(kHz) = {m['a']:g} / (R_{{T}}(kΩ) + {m['b']:g})")
    return (f"R_{{T}}(kΩ) = {m['a']:g} · f_{{SW}}(kHz)^{{{m['b']:g}}}",
            f"f_{{SW}} = (R_{{T}} / {m['a']:g})^{{1/{m['b']:g}}}")


# kept for callers and tests that use the buck helpers directly
def op_point(p: dict, vin: float, fsw: float, io: float | None = None) -> dict:
    return tp.op_point("buck", p, {}, vin, fsw, io)


def losses(p: dict, vin: float, fsw: float, io: float, tj: float | None = None) -> dict:
    return tp.losses("buck", p, {}, vin, fsw, io, tj)


# -- main ---------------------------------------------------------------------------------------------

def analyze(design: dict, *, detail: bool = True) -> dict:
    # extreme (but valid) inputs can push a pole to 0 or ∞: the results come back as null, not as log noise
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        return _analyze(design, detail=detail)


def _analyze(design: dict, *, detail: bool = True) -> dict:
    pid = design.get("preset", "lm61460")
    pre = preset(pid)
    p = {**defaults(pid), **{k: float(v) for k, v in (design.get("params") or {}).items() if v is not None}}
    validate(p, pre)
    feat, ctrl = pre["features"], pre["control"]
    topo = pre.get("topology", "buck")
    buck = topo == "buck"
    r: dict[str, Any] = {}
    vo, io = p["vout"], p["iout"]
    vins = {"min": p["vinMin"], "nom": p["vinNom"], "max": p["vinMax"]}
    rhs, rls, rdc = p["rdsHS"] / 1e3, p["rdsLS"] / 1e3, p["dcr"] / 1e3
    ton, toff = p["tonMin"] * 1e-9, p["toffMin"] * 1e-9
    diode = feat.get("rectifier") == "diode"
    sections: list[dict] = []
    checks: list[dict] = []

    def check(st: str, title: str, detail_: str) -> None:
        checks.append({"status": st, "title": title, "detail": detail_})

    # 1. supply and load
    dv_rip = p["ripPct"] / 100 * vo
    dv_tr = p["dvPct"] / 100 * vo
    spec_rows = [inp("vinNom"), inp("vinMax"), inp("vinMin"), inp("vout"), inp("iout")]
    if not buck:
        spec_rows.append(inp("etaEst"))
    spec_rows += [
        inp("ripPct"), out("Output ripple target", dv_rip * 1e3, "mVpp", 1, "ΔV_{OUT} = ripple % × V_{OUT}"),
        inp("dvPct"), out("Load-step deviation target", dv_tr * 1e3, "mV", 1, "ΔV_{TR} = deviation % × V_{OUT}"),
        inp("ioh"), inp("iol"), inp("taMax")]
    sections.append({"id": "spec", "title": "Supply and load", "rows": spec_rows,
                     "note": "V_{OUT} is the magnitude of the negative output." if topo == "ibb" else None})

    # 2. switching frequency
    f_max = p["fMax"] * 1e3
    d_of = {k: tp.duty(topo, p, feat, v) for k, v in vins.items()}
    if buck:
        r["fMaxTon"] = min(vo / (p["vinMax"] * ton), f_max) if ton > 0 else f_max
        vin_eff = p["vinMin"] - io * (rhs + rdc)
        r["fMaxToff"] = min((vin_eff - vo) / (vin_eff * toff), f_max) if toff > 0 else math.nan
        ton_fx = "f = V_{OUT} / (V_{IN,max} · t_{ON,min}), capped at f_{max}"
        toff_fx = "V′ = V_{IN,min} − I_{OUT}(R_{DS,HS} + DCR); f = (V′ − V_{OUT}) / (V′ · t_{OFF,min})"
    else:
        r["fMaxTon"] = min(d_of["max"] / ton, f_max) if ton > 0 else f_max
        r["fMaxToff"] = min((1 - d_of["min"]) / toff, f_max) if toff > 0 else math.nan
        ton_fx = "f = D_{min} / t_{ON,min}, D_{min} at V_{IN,max}; capped at f_{max}"
        toff_fx = "f = (1 − D_{max}) / t_{OFF,min}, D_{max} at V_{IN,min}"
    fixed = feat["rt"]["model"] == "fixed"  # the IC sets f_SW itself (e.g. DCS-Control on-time timer)
    direct = fixed or feat["rt"]["model"] == "direct"  # no RT resistor
    if not direct:
        rt_calc = fsw_to_rt(feat, p["fsw"] * 1e3)
        rt_fx, fsw_fx = rt_formula(feat)
    fsw = feat["rt"]["khz"] * 1e3 if fixed else p["fsw"] * 1e3 if direct else rt_to_fsw(feat, p["rt"])
    r["fsw"] = fsw
    freq_rows = []
    if ton > 0:
        freq_rows.append(out("Max f_{SW} at V_{IN} max (on-time limit)", r["fMaxTon"] / 1e3, "kHz", 0, ton_fx,
                             ok(fsw <= r["fMaxTon"] * 1.001)))
    if toff > 0:
        freq_rows.append(out("Max f_{SW} at V_{IN} min (off-time limit)", r["fMaxToff"] / 1e3, "kHz", 0, toff_fx,
                             "bad" if r["fMaxToff"] < p["fMin"] * 1e3 else ok(fsw <= r["fMaxToff"] * 1.001)))
    if fixed:
        k_on = feat["rt"]["ton_ns"]
        freq_rows += [
            out("Switching frequency (set by the IC)", fsw / 1e3, "kHz", 0,
                f"T_{{ON}} = V_{{OUT}} / V_{{IN}} · {k_on:g} ns, so f_{{SW}} = 1 / {k_on:g} ns in PWM",
                hint="PWM at moderate and heavy load; in power-save mode the frequency falls with the load."),
            out("On-time", [vo / vins[k] * k_on for k in ORDER], "ns", 0, f"T_{{ON}} = V_{{OUT}} / V_{{IN}} · {k_on:g} ns"),
        ]
    else:
        freq_rows.append(inp("fsw"))
    if not direct:
        freq_rows += [
            out("R_{T} for target, nearest E96", [rt_calc, eseries.nearest(rt_calc)], "kΩ", [2, 1], rt_fx,
                suggest=("rt", eseries.nearest(rt_calc)),
                hint=f"{feat['rt']['min_kohm']:g} kΩ to {feat['rt']['max_kohm']:g} kΩ."),
            inp("rt"),
            out("Resulting f_{SW}", fsw / 1e3, "kHz", 1, fsw_fx, ok(p["fMin"] * 1e3 * 0.99 <= fsw <= f_max * 1.01)),
        ]
    if buck and ton > 0:
        ton_vmax = (io * rdc + vo) / (p["vinMax"] - io * rhs) / fsw
        freq_rows.append(out("On-time at V_{IN} max", ton_vmax * 1e9, "ns", 0,
                             "t_{ON} = (V_{OUT} + I_{OUT}·DCR) / ((V_{IN,max} − I_{OUT}·R_{DS,HS}) · f_{SW})",
                             "ok" if ton_vmax >= ton else "warn"))
        if toff > 0:
            vin_min_ff = (vo + io * rdc) / (1 - toff * fsw) + io * rhs if toff * fsw < 1 else math.inf
            freq_rows.append(out("Lowest V_{IN} at full frequency", vin_min_ff, "V", 2,
                                 "V_{IN} = (V_{OUT} + I_{OUT}·DCR) / (1 − t_{OFF,min}·f_{SW}) + I_{OUT}·R_{DS,HS}",
                                 "ok" if vin_min_ff <= p["vinMin"] else "warn"))
        vin_max_ff = min(vo / (ton * fsw), p["vinAbs"]) if ton > 0 else p["vinAbs"]
        vout_min = p["vinMax"] * ton * fsw
        freq_rows += [
            out("Highest V_{IN} at full frequency", vin_max_ff, "V", 1,
                "V_{IN} = V_{OUT} / (t_{ON,min} · f_{SW}), capped at V_{IN,abs}", "ok" if vin_max_ff >= p["vinMax"] else "warn"),
            out("Lowest V_{OUT} at V_{IN} max", vout_min, "V", 3, "V_{OUT,min} = V_{IN,max} · t_{ON,min} · f_{SW}",
                ok(vout_min <= vo)),
        ]
    elif not buck:
        d_fx = ("D = (V_{OUT} + V_{D} − V_{IN}) / (V_{OUT} + V_{D})" if topo == "boost"
                else "D = (|V_{OUT}| + V_{D}) / (V_{IN} + |V_{OUT}| + V_{D})")
        d_lim = p.get("dMax", 100) / 100
        freq_rows += [
            out("Duty cycle", [d_of[k] * 100 for k in ORDER], "%", 1, d_fx,
                [ok(d_of[k] <= d_lim) for k in ORDER], hint="V_{D} is the rectifier diode drop (0 for a synchronous FET)."),
            out("On-time at V_{IN} max", d_of["max"] / fsw * 1e9, "ns", 0, "t_{ON} = D_{min} / f_{SW}",
                "ok" if d_of["max"] / fsw >= ton else "warn"),
        ]
    sections.append({"id": "freq", "title": "Switching frequency", "rows": freq_rows,
                     "tri": None if buck and not fixed else ["V_{IN} max", "nom", "min"]})

    # 3. inductor
    ops = {k: tp.op_point(topo, p, feat, v, fsw) for k, v in vins.items()}
    r["ops"] = ops
    l_rows: list[dict] = [inp("kind")]
    if buck:
        vin_l = p["vinNom"] if feat.get("l_ripple_at") == "nom" else p["vinMax"]
        l_rip = (vin_l - vo) / (io * p["kind"]) * vo / (vin_l * fsw) * 1e6
        l_rows.append(out(f"L for ripple at V_{{IN}} {'nom' if vin_l == p['vinNom'] else 'max'}", l_rip, "µH", 3,
                          "L = (V_{IN} − V_{OUT}) / (K · I_{OUT}) × V_{OUT} / (V_{IN} · f_{SW})"))
    else:
        il_dc = ops["min"]["il"]
        l_rows.append(out("Inductor DC current at V_{IN} min", il_dc, "A", 3,
                          "I_{L} = V_{OUT} · I_{OUT} / (η · V_{IN,min})" if topo == "boost"
                          else "I_{L} = I_{OUT} + V_{OUT} · I_{OUT} / (η · V_{IN,min})"))
        if topo == "boost":
            if d_of["max"] <= 0.5 <= d_of["min"]:
                l_rip = (vo + tp.vrect(p, feat)) / (il_dc * p["kind"]) / (4 * fsw) * 1e6
                l_fx = "L = (V_{OUT} + V_{D}) / (I_{L} · K) × 1 / (4 f_{SW}), D = 50 % is in range"
            else:
                k_half = min(CASES, key=lambda k: abs(d_of[k] - 0.5))
                l_rip = vins[k_half] / (il_dc * p["kind"]) * d_of[k_half] / fsw * 1e6
                l_fx = f"L = V_{{IN}} / (I_{{L}} · K) × D / f_{{SW}}, at V_{{IN}} {k_half} (D closest to 50 %)"
        else:
            l_rip = p["vinMax"] * d_of["max"] / (il_dc * p["kind"] * fsw) * 1e6
            l_fx = "L = V_{IN,max} · D / (K · I_{L} · f_{SW}), ripple largest at V_{IN,max}"
        l_rows.append(out("L for ripple", l_rip, "µH", 3, l_fx))
    l_min = l_rip
    if feat.get("l_stability") and buck:
        l_stab = feat["l_stability"]["k"] * vo / (fsw / 1e6)
        l_min = max(l_rip, l_stab)
        l_rows.append(out("L to avoid subharmonic oscillation", l_stab, "µH", 3,
                          f"L(µH) = {feat['l_stability']['k']:g} × V_{{OUT}} / f_{{SW}}(MHz)"))
        r["lStab"] = l_stab
    l_std = eseries.next_up(l_min)
    r["lMin"] = l_min
    l_rows += [
        out("Minimum L, next standard value", [l_min, l_std], "µH", [3, 2],
            "L_{min} = max(L_{ripple}, L_{stability})" if "lStab" in r else "next standard value ≥ L",
            suggest=("L", l_std, "Lder")),
        inp("L"), inp("Lder"), inp("dcr")]
    ipk_max = max(o["ipk"] for o in ops.values())
    rip_fx = ("ΔI_{L} = V_{OUT}(V_{IN} − V_{OUT}) / (V_{IN} · L_{derated} · f_{SW})" if buck
              else "ΔI_{L} = V_{IN} · D / (L_{derated} · f_{SW})")
    l_rows += [
        out("Ripple current ΔI_{L}", [ops[k]["ripple"] for k in ORDER], "A", 2, rip_fx),
        out("Inductor RMS current", [ops[k]["irms"] for k in ORDER], "A", 2, "I_{L,rms} = √(I_{L}^{2} + ΔI_{L}^{2}/12)"),
        out("Inductor peak current", [ops[k]["ipk"] for k in ORDER], "A", 2, "I_{L,pk} = I_{L} + ΔI_{L}/2",
            [ok(ops[k]["ipk"] < p["icl"]) for k in ORDER]),
    ]
    if ctrl == "pcm_internal":
        l_rows.append(out("Lowest I_{OUT} for CCM", [ops[k]["iomin"] for k in ORDER], "A", 2,
                          "I_{OUT,min} = 0.25 · I_{rated} − ΔI_{L}/2",
                          hint="Conservative; below this the part enters DCM/PFM in auto mode."))
    elif not buck:
        l_rows.append(out("CCM boundary load", [ops[k]["io_crit"] for k in ORDER], "A", 3,
                          "I_{OUT,crit} = ΔI_{L}/2 · (1 − D)", hint="Below this load the converter runs in DCM."))
    isat = min(ipk_max / 0.8, p["icl"])
    l_rows.append(out("Suggested I_{sat}", isat, "A", 2, "I_{sat} = min(I_{L,pk} / 0.8, I_{CL,min})",
                      hint="Most conservative: rate I_{sat} at the switch current limit."))
    io_cap = tp.io_max(topo, p, feat, p["vinMin"], fsw, p["icl"])
    r["ioMax"] = io_cap
    if not buck:
        l_rows.append(out("Maximum output current at V_{IN} min", io_cap, "A", 3,
                          "I_{OUT,max} = V_{IN,min} (I_{LIM} − ΔI_{L}/2) η / V_{OUT}" if topo == "boost"
                          else "I_{OUT,max} = (I_{LIM} − ΔI_{L}/2) · η V_{IN} / (η V_{IN} + |V_{OUT}|)",
                          ok(io <= io_cap)))
    sections.append({"id": "ind", "title": "Output inductor" if buck else "Inductor", "rows": l_rows,
                     "tri": ["V_{IN} max", "nom", "min"]})

    # slope compensation (external R_SC)
    if feat.get("slope_comp"):
        sc = feat["slope_comp"]
        sc_ideal = vo / (p["Lder"] * 1e-6)  # A/s
        rsc_calc = sc["a"] / (fsw / 1e3) + sc["b"] / (sc_ideal / 1e6) - sc["c"]
        sc_act = pcm.slope(p, feat, fsw)
        t_on_lo = d_of["min"] / fsw
        il_max = p["icl"] - sc_act * t_on_lo
        kl_max = 2 * ((p["icl"] - sc_act / fsw * d_of["min"] - 0.25) / io - 1)
        r["ilMax"] = il_max
        sections.append({"id": "slope", "title": "Slope compensation", "rows": [
            out("Ideal slope", sc_ideal / 1e6, "A/µs", 3, "SC_{ideal} = V_{OUT} / L"),
            out("R_{SC} for ideal slope, nearest E96", [rsc_calc, eseries.nearest(rsc_calc)], "kΩ", [1, 1],
                f"R_{{SC}}(kΩ) = {sc['a']:g} / f_{{SW}}(kHz) + {sc['b']:g} / SC(A/µs) − {sc['c']:g}",
                suggest=("rsc", eseries.nearest(rsc_calc))),
            inp("rsc"),
            out("Slope compensation set", sc_act / 1e6, "A/µs", 3,
                f"SC = {sc['b']:g} / (R_{{SC}} + {sc['c']:g} − {sc['a']:g}/f_{{SW}})",
                "ok" if sc_act >= 0.5 * sc_ideal else "warn",
                hint="At least half the ideal slope keeps the inner loop stable at any duty cycle."),
            out("Current available at V_{IN} min", il_max, "A", 2, "I_{L,max} = I_{HS,lim} − SC · t_{ON}",
                ok(ipk_max < il_max)),
            out("Largest ripple ratio allowed", kl_max, "×I_{OUT}", 3,
                "K_{L,max} = 2((I_{HS,lim} − SC/f_{SW} · V_{OUT}/V_{IN} − 0.25 A)/I_{O} − 1)",
                ok(p["kind"] <= kl_max)),
        ]})

    # slope compensation as a fraction of the inductor down-slope (topology exploration)
    if feat.get("slope_ratio"):
        qs = {k: pcm.params(p, feat, topo, vins[k], fsw) for k in CASES}
        sections.append({"id": "slope", "title": "Slope compensation", "tri": ["V_{IN} max", "nom", "min"], "rows": [
            inp("seK"),
            out("Inductor down-slope", [pcm.down_slope(p, feat, topo, vins[k]) / 1e6 for k in ORDER], "A/µs", 3,
                {"buck": "m_{2} = V_{OUT} / L", "boost": "m_{2} = (V_{OUT} + V_{D} − V_{IN}) / L",
                 "ibb": "m_{2} = (|V_{OUT}| + V_{D}) / L"}[topo]),
            out("Slope compensation S_{e}", [qs[k]["se"] / 1e6 for k in ORDER], "A/µs", 3, "S_{e} = k · m_{2}"),
            out("Sampling-pole Q", [qs[k]["Q"] for k in ORDER], "", 2, "Q = 1 / (π · (m_{c}(1 − D) − 0.5)),  m_{c} = 1 + S_{e} / S_{n}",
                [("bad" if not math.isfinite(qs[k]["Q"]) else "ok" if qs[k]["Q"] <= 2 else "warn") for k in ORDER],
                hint="Q near 0.6 is well damped; above about 2 the inner loop rings at f_{SW}/2."),
        ]})

    # 4. output capacitor
    co_eff = p["coCer"] * (1 - p["coCerDer"] / 100) + p["coEl"] * (1 - p["coElDer"] / 100)
    di = abs(p["ioh"] - p["iol"])
    if buck:
        rip_max = ops["max"]["ripple"]
        c_rip = rip_max / (8 * fsw * dv_rip) * 1e6
        co_rows = [out("Output RMS ripple current", ops["max"]["cout_rms"], "A", 3, "I_{CO,rms} = ΔI_{L,max} / √12")]
        if feat.get("cout_rules") == "lm61460":
            c03 = 5250 * (fsw / 1e3) ** -0.5 / min(vo, 14) ** 0.85
            c01 = c03 * (p["ioh"] - p["iol"]) / 6 * (6 / p["dvPct"]) ** 2
            co_req = max(c01, c_rip, c03)
            co_rows += [
                out("C for load step (C01)", c01, "µF", 1, "C01 = C03 × (I_{OH} − I_{OL}) / 6 × (6 / deviation %)^{2}"),
                out("C for ripple (C02)", c_rip, "µF", 1, "C02 = ΔI_{L,max} / (8 · f_{SW} · ΔV_{OUT})"),
                out("C for stability (C03)", c03, "µF", 1,
                    "C03(µF) = 5250 · f_{SW}(kHz)^{−0.5} / min(V_{OUT}, 14)^{0.85}"),
            ]
        elif feat.get("cout_rules") == "window":  # internally compensated: the datasheet's C_OUT range governs
            c_win = feat["lc_range"]["C"][0]
            co_req = max(c_win, c_rip)
            co_rows += [
                out("C for ripple", c_rip, "µF", 2, "C_{OUT} > ΔI_{L,max} / (8 · f_{SW} · ΔV_{OUT,ripple})"),
                out("C from the stable range (minimum)", c_win, "µF", 1, "datasheet Recommended Operating Conditions",
                    hint="The transient response is set by the internal control; see the datasheet's load-transient plots."),
            ]
        else:
            c_tr = 2 * di / (fsw * dv_tr) * 1e6
            co_req = max(c_tr, c_rip)
            co_rows += [
                out("C for load step", c_tr, "µF", 1, "C_{OUT} > 2 · ΔI_{O} / (f_{SW} · ΔV_{OUT})"),
                out("C for ripple", c_rip, "µF", 1, "C_{OUT} > ΔI_{L,max} / (8 · f_{SW} · ΔV_{OUT,ripple})"),
            ]
        esr_max = dv_rip / rip_max * 1e3 if rip_max > 0 else math.inf
        esr_fx = "ESR_{max} = ΔV_{OUT} / ΔI_{L,max}"
        v_ripple = tp.vout_ripple(topo, ops["max"], io, fsw, co_eff, p["esr"])
    else:
        dmax_op = ops["min"]
        c_rip = dmax_op["D"] * io / (fsw * dv_rip) * 1e6
        c_tr = di / (TAU * p["fco"] * 1e3 * dv_tr) * 1e6
        co_req = max(c_rip, c_tr)
        esr_max = (dv_rip - dmax_op["D"] * io / (fsw * co_eff * 1e-6)) / dmax_op["ripple"] * 1e3 if co_eff > 0 else -1
        esr_fx = "ESR_{max} = (ΔV_{OUT} − D_{max} I_{OUT} / (f_{SW} C_{OUT})) / ΔI_{L}"
        v_ripple = max(tp.vout_ripple(topo, ops[k], io, fsw, co_eff, p["esr"]) for k in CASES)
        co_rows = [
            out("Output RMS ripple current", dmax_op["cout_rms"], "A", 3, "I_{CO,rms} = I_{OUT} √(D_{max} / (1 − D_{max}))"),
            out("C for ripple", c_rip, "µF", 1, "C_{OUT} ≥ D_{max} · I_{OUT} / (f_{SW} · ΔV_{OUT})"),
            out("C for load step", c_tr, "µF", 1, "C_{OUT} ≥ ΔI_{TRAN} / (2π · f_{co} · ΔV_{TRAN})",
                hint="Uses the target crossover f_{co} set in the compensation step."),
        ]
    r.update(coEff=co_eff, coReq=co_req, vRipple=v_ripple, dvRip=dv_rip, dvTr=dv_tr)
    co_rows += [
        inp("coCer"), inp("coCerDer"), inp("coEl"), inp("coElDer"), inp("esr"),
        out("Effective C_{OUT}", co_eff, "µF", 1, "C_{eff} = C_{cer}(1 − d_{cer}) + C_{el}(1 − d_{el})",
            ok(co_eff >= co_req), hint="Must exceed every requirement above."),
        out("ESR limit for ripple", esr_max, "mΩ", 1, esr_fx, ok(p["esr"] <= esr_max)),
        out("Estimated output ripple", v_ripple * 1e3, "mVpp", 2,
            "ΔV = ΔI_{L,max} / (8 · f_{SW} · C_{eff}) + ΔI_{L,max} · ESR" if buck
            else "ΔV = I_{OUT} · D / (f_{SW} · C_{eff}) + ΔI_{L} · ESR",
            "ok" if v_ripple <= dv_rip else "warn"),
    ]
    sections.append({"id": "cout", "title": "Output capacitor", "rows": co_rows})

    # 5. compensation / feedforward
    vin_comp = p["vinMin"]
    if ctrl == "pcm" and feat.get("comp") == "external":
        comp = pcm.compensation(p, feat, topo, vin_comp, fsw)
        c1_std = eseries.nearest(comp["c1"], eseries.E12)
        if buck:
            r3_fx = "R3 = 2π · f_{co} · V_{OUT} · C_{OUT} / (g_{m,ea} · V_{REF} · g_{m,ps})"
            c1_label, c1_fx = "C1 to cancel the modulator pole, E12", "C1 = C_{OUT} · R_{L} / R3"
        else:
            r3_fx = "R3 = 1 / (g_{m,ea} · K_{FB} · |G_{ps}(f_{co})|), power stage from the model at V_{IN} min"
            c1_label, c1_fx = "C1 for a zero at f_{co}/10, E12", "C1 = 1 / (2π · R3 · f_{co} / 10)"
        comp_rows = [
            inp("fco"),
            out("R3 for target crossover, E96", [comp["r3"], eseries.nearest(comp["r3"])], "kΩ", [2, 2], r3_fx,
                suggest=("r3", eseries.nearest(comp["r3"]))),
            inp("r3"),
            out(c1_label, [comp["c1"], c1_std], "nF", [2, 1], c1_fx, suggest=("c1", c1_std)),
            inp("c1"),
            out("C2 to cancel the ESR zero", comp["c2"], "pF", 0, "C2 = C_{OUT} · R_{ESR} / R3", hint="Optional."),
            inp("c2"),
            out("Modulator pole", comp["fp_mod"], "Hz", 0,
                {"buck": "f_{p} ≈ 1 / (2π · C_{OUT} · R_{L})", "boost": "f_{p} = 2 / (2π · R_{L} · C_{OUT})",
                 "ibb": "f_{p} = (1 + D) / (2π · R_{L} · C_{OUT})"}[topo]),
        ]
        if not buck:
            comp_rows.append(out("Right-half-plane zero at V_{IN} min", comp["frhp"] / 1e3, "kHz", 2,
                                 "R_{L}(1 − D)^{2} / (2π L)" + (" " if topo == "boost" else " / D"),
                                 ok(p["fco"] * 1e3 <= comp["frhp"] / 3),
                                 hint="Keep the crossover below f_{RHP}/3."))
        comp_rows.append(inp("cff"))
        sections.append({"id": "comp", "title": "Loop compensation (Type 2)", "rows": comp_rows})
        r["frhp"] = comp["frhp"]
    elif ctrl != "dcs":  # internally compensated DCS-type parts have no feedforward network
        z3 = 1 / (TAU * p["rfbt"] * 1e3 * p["cff"] * 1e-12) if p["cff"] > 0 else math.inf
        ff_rows = [inp("rff"), inp("cff"),
                   out("C_{FF} zero", z3 / 1e3, "kHz", 1, "f_{Z} = 1 / (2π · R_{FBT} · C_{FF})"),
                   out("C_{FF} pole", z3 * vo / p["vref"] / 1e3, "kHz", 1, "f_{P} = f_{Z} × V_{OUT} / V_{REF}")]
        if not buck:
            m0 = pcm.params(p, feat, topo, vin_comp, fsw)
            r["frhp"] = m0["frhp"]
            ff_rows.append(out("Right-half-plane zero at V_{IN} min", m0["frhp"] / 1e3, "kHz", 2,
                               "R_{L}(1 − D)^{2} / (2π D L)" if topo == "ibb" else "R_{L}(1 − D)^{2} / (2π L)",
                               hint="The crossover must stay well below it."))
            ff_rows.insert(0, inp("fco"))
        sections.append({"id": "ff", "title": "Feedforward network", "rows": ff_rows})

    # 6. input capacitor
    cin_target = p["vinNom"] * p["cinRipPct"] / 100
    if buck:
        d_lo, d_hi = vo / p["vinMax"], min(1.0, vo / p["vinMin"])
        worst = 0.25 if d_lo <= 0.5 <= d_hi else max(d_lo * (1 - d_lo), d_hi * (1 - d_hi))
        icin = io * math.sqrt(worst)
        icin_fx = "I_{CIN,rms} = I_{OUT}·√(D(1 − D)), D = V_{OUT}/V_{IN}; peaks at I_{OUT}/2 when D = 0.5"
        q_in = io * 0.25
        cin_fx, rip_in_fx = ("C_{IN} = 0.25 · I_{OUT} / (ΔV_{IN} · f_{SW})", "ΔV_{IN} = 0.25 · I_{OUT} / (C_{IN} · f_{SW})")
    elif topo == "boost":
        icin = max(o["cin_rms"] for o in ops.values())
        icin_fx = "I_{CIN,rms} = ΔI_{L} / √12 (continuous input current)"
        q_in = max(o["ripple"] for o in ops.values()) / 4
        cin_fx, rip_in_fx = ("C_{IN} = ΔI_{L} / (4 · f_{SW} · ΔV_{IN})", "ΔV_{IN} = ΔI_{L} / (4 · f_{SW} · C_{IN})")
    else:
        icin = max(o["cin_rms"] for o in ops.values())
        icin_fx = "I_{CIN,rms} = I_{L} · √(D(1 − D)) (pulsed input current)"
        q_in = max(o["il"] * o["D"] * (1 - o["D"]) for o in ops.values())
        cin_fx, rip_in_fx = ("C_{IN} = I_{L} · D(1 − D) / (f_{SW} · ΔV_{IN})", "ΔV_{IN} = I_{L} · D(1 − D) / (f_{SW} · C_{IN})")
    cin_rip = q_in / (cin_target * fsw) * 1e6 if cin_target > 0 else math.inf
    cin_min = max(cin_rip, p["cinIC"])
    cin_ripple = q_in / (p["cin"] * 1e-6 * fsw) if p["cin"] > 0 else math.inf
    r.update(icin=icin, cinMin=cin_min)
    sections.append({"id": "cin", "title": "Input capacitor", "rows": [
        out("Input RMS current, worst case", icin, "A", 2, icin_fx),
        inp("cinRipPct"),
        out("Input ripple target", cin_target * 1e3, "mV", 0, "ΔV_{IN} = V_{IN,nom} × ripple %"),
        out("C_{IN} for ripple target", cin_rip, "µF", 2, cin_fx),
        out("Minimum C_{IN}", cin_min, "µF", 2, f"max(C_{{IN,ripple}}, {p['cinIC']:g} µF for the IC)"),
        inp("cin"),
        out("Estimated input ripple", cin_ripple * 1e3, "mV", 1, rip_in_fx, ok(p["cin"] >= cin_min)),
    ]})

    # 7. UVLO
    uv = feat.get("uvlo")
    von = voff = None
    if not uv:
        pass
    elif uv["model"] == "ratio":
        vr = uv["ven_rise"]
        vf = uv.get("ven_fall")
        rpd = uv.get("r_pd")  # internal EN pull-down (kΩ), in parallel with R_ENB
        rb_eff = (p["renb"] * rpd / (p["renb"] + rpd)) if rpd else p["renb"]
        # in an inverting buck-boost the divider spans V_IN + |V_OUT| (IC ground is −V_OUT)
        shift = vo if topo == "ibb" else 0.0
        rb_need = p["rent"] * vr / (p["vinMin"] + shift - vr)
        renb_calc = 1 / (1 / rb_need - 1 / rpd) if rpd and rb_need < rpd else rb_need
        von = vr * (p["rent"] + rb_eff) / rb_eff - shift
        voff = (vf * (p["rent"] + rb_eff) / rb_eff if vf else (von + shift) * (1 - uv["hyst"])) - shift
        par = f" ∥ {rpd:g} kΩ pull-down" if rpd else ""
        uv_rows = [
            inp("rent"),
            out("R_{ENB} for start at V_{IN} min, E96", [renb_calc, eseries.nearest(renb_calc)], "kΩ", [2, 1],
                f"R_{{ENB}}{par} = R_{{ENT}} × {vr:g} / (V_{{IN,min}} − {vr:g})", suggest=("renb", eseries.nearest(renb_calc))),
            inp("renb"),
            out("Turn-on voltage", von, "V", 2, f"V_{{ON}} = {vr:g} × (R_{{ENT}} + R_{{ENB}}{par}) / R_{{ENB}}{par}", ok(von <= p["vinMin"])),
            out("Turn-off voltage", voff, "V", 2,
                f"V_{{OFF}} = {vf:g} × (R_{{ENT}} + R_{{ENB}}) / R_{{ENB}}" if vf else f"V_{{OFF}} = V_{{ON}} × (1 − {uv['hyst']:g})"),
            out("EN voltage at V_{IN} max", p["vinMax"] * rb_eff / (p["rent"] + rb_eff), "V", 2,
                "V_{EN} = V_{IN,max} × R_{ENB} / (R_{ENT} + R_{ENB})"),
        ]
    else:
        vr, vf, ip, ih = uv["ven_rise"], uv["ven_fall"], uv["ip"] * 1e-6, uv["ih"] * 1e-6
        r1 = (p["vStart"] * vf / vr - p["vStop"]) / (ip * (1 - vf / vr) + ih) / 1e3
        r2 = r1 * vf / (p["vStop"] - vf + r1 * 1e3 * (ip + ih))
        rt_, rb_ = p["rent"] * 1e3, p["renb"] * 1e3
        von = vr + rt_ * (vr / rb_ - ip)
        voff = vf + rt_ * (vf / rb_ - ip - ih)
        uv_rows = [
            inp("vStart"), inp("vStop"),
            out("R1 (EN top) for start/stop, E96", [r1, eseries.nearest(r1)], "kΩ", [2, 1],
                f"R1 = (V_{{START}} · {vf:g}/{vr:g} − V_{{STOP}}) / (I_{{p}}(1 − {vf:g}/{vr:g}) + I_{{h}}), "
                f"I_{{p}} = {uv['ip']:g} µA, I_{{h}} = {uv['ih']:g} µA", suggest=("rent", eseries.nearest(r1))),
            inp("rent"),
            out("R2 (EN bottom), E96", [r2, eseries.nearest(r2)], "kΩ", [2, 1],
                f"R2 = R1 · {vf:g} / (V_{{STOP}} − {vf:g} + R1(I_{{p}} + I_{{h}}))", suggest=("renb", eseries.nearest(r2))),
            inp("renb"),
            out("Turn-on voltage", von, "V", 2, f"V_{{ON}} = {vr:g} + R1 · ({vr:g}/R2 − I_{{p}})", ok(von <= p["vinMin"])),
            out("Turn-off voltage", voff, "V", 2, f"V_{{OFF}} = {vf:g} + R1 · ({vf:g}/R2 − I_{{p}} − I_{{h}})"),
        ]
    r.update(von=von, voff=voff)
    if uv:
        sections.append({"id": "uvlo", "title": "UVLO divider", "tag": "optional", "rows": uv_rows,
                         "note": "EN is referenced to the IC ground, which is −V_{OUT} in an inverting buck-boost." if topo == "ibb" else None})

    # 8. feedback divider, or an output voltage picked from the IC's table with one resistor (VSET)
    vtab = feat.get("vset")
    if vtab:
        vset, rset = min(vtab["table"], key=lambda e: abs(e[0] - vo))
        verr = (vset / vo - 1) * 100
        r.update(voutSet=vset, voutErr=verr, rset=rset)
        sections.append({"id": "fb", "title": "Output voltage selection (VSET)", "rows": [
            out("Nearest available V_{OUT}", vset, "V", 2, "one of the IC's fixed settings, chosen by R_{SET} to GND",
                "ok" if abs(verr) < 0.01 else "bad",
                hint=f"Available: {', '.join(f'{v:g}' for v, _ in vtab['table'])} V."),
            out("R_{SET} (E96, 1 %, ±200 ppm/°C)", rset / 1e3, "kΩ", 3, "datasheet Table 1; 0 means VSET to GND",
                hint="Keep VSET free of more than 100 pF and of leakage: the IC reads R_{SET} once at start-up."),
        ]})
    else:
        rfbb_calc = p["rfbt"] * p["vref"] / (vo - p["vref"]) if vo > p["vref"] else math.inf
        vset = p["vref"] * (1 + p["rfbt"] / p["rfbb"])
        verr = (vset / vo - 1) * 100
        r.update(voutSet=vset, voutErr=verr)
    if not vtab:
        sections.append({"id": "fb", "title": "Output voltage divider", "rows": [
          inp("rfbt"),
          out("R_{FBB} calculated, E96", [rfbb_calc, eseries.nearest(rfbb_calc)], "kΩ", [2, 2],
              "R_{FBB} = R_{FBT} × V_{REF} / (V_{OUT} − V_{REF})", suggest=("rfbb", eseries.nearest(rfbb_calc))),
          inp("rfbb"),
          out("Resulting V_{OUT}", vset, "V", 4, "V_{OUT} = V_{REF} × (1 + R_{FBT} / R_{FBB})", "ok" if abs(verr) <= 1 else "warn"),
          out("Setpoint error", verr, "%", 2, "(V_{OUT,set} / V_{OUT} − 1) × 100"),
      ]})

    # 9. soft-start
    ss = feat.get("soft_start")
    if ss:
        v_ss = ss.get("v", ss.get("k", 1) * p["vref"])
        tss = p["css"] * 1e-9 * v_ss / (ss["iss"] * 1e-6) * 1e3
        what = f"{ss['k']:g} · V_{{REF}}" if "k" in ss else f"{ss['v']:g} V"
        sections.append({"id": "ss", "title": "Soft-start", "rows": [
            inp("css"),
            out("Soft-start time", tss, "ms", 2, f"t_{{SS}} = C_{{SS}} · {what} / I_{{SS}}, I_{{SS}} = {ss['iss']:g} µA",
                hint=ss.get("hint", "")),
        ]})
        r["tss"] = tss

    # stability window of internally compensated hysteretic / DCS-type parts
    lc = feat.get("lc_range")
    if lc:
        lo_l, hi_l = lc["L"]
        lo_c, hi_c = lc["C"]
        sections.append({"id": "lcwin", "title": "Stability (internal compensation)", "rows": [
            out("Effective inductance", p["Lder"], "µH", 2, f"datasheet range {lo_l:g} to {hi_l:g} µH",
                ok(lo_l <= p["Lder"] <= hi_l)),
            out("Effective output capacitance", co_eff, "µF", 1, f"datasheet range {lo_c:g} to {hi_c:g} µF, after DC bias",
                ok(lo_c <= co_eff <= hi_c)),
        ], "note": lc.get("note")})
    dly = feat.get("ilim_delay_ns")
    if dly:
        ipk_dyn = p["icl"] + (p["vinMax"] - vo) / (p["Lder"] * 1e-6) * dly * 1e-9
        r["ipkDyn"] = ipk_dyn
        for sct in sections:
            if sct["id"] == "ind":
                sct["rows"].append(out("Peak current in current limit (with delay)", ipk_dyn, "A", 3,
                                       f"I_{{peak}} = I_{{LIMF}} + (V_{{IN}} − V_{{OUT}}) / L · {dly:g} ns",
                                       hint="Rate I_{sat} above this for overload and short circuit."))

    # 10. losses and junction temperature at the maximum ambient (R_DS(on) follows T_J)
    tjs = {k: tp.solve_tj(topo, p, feat, vins[k], fsw, io, p["taMax"]) for k in CASES}
    worst_t = max(CASES, key=lambda k: tjs[k][0])
    tj, lw = tjs[worst_t]
    p_ic_max = lw["pic"]
    runaway = not math.isfinite(tj)
    eff_25 = tp.solve_tj(topo, p, feat, p["vinNom"], fsw, io, TA_EFF)[1]["eff"]
    r.update(tj=tj, pIcMax=p_ic_max, effNom=eff_25)
    t_hot = p.get("rdsTHot", 125)
    th_rows = [
        out(f"Junction temperature at T_{{A}} max (V_{{IN}} {worst_t})", tj, "°C", 1,
            "T_{J} = T_{A} + P_{IC}(T_{J}) · R_{θJA}, solved by iteration because R_{DS(on)} rises with T_{J}",
            "bad" if runaway or tj > p["tjMax"] else "warn" if tj > p["tjMax"] - 10 else "ok",
            hint="Thermal runaway: losses grow faster than the board removes heat." if runaway else ""),
        out(f"{'Switch' if not buck else 'High-side'} R_{{DS(on)}} at T_{{J}}", lw["rhs"] * 1e3, "mΩ", 1,
            f"R(T_{{J}}) = R_{{25}} + (R_{{hot}} − R_{{25}})(T_{{J}} − 25) / ({t_hot:g} − 25)"),
    ]
    if not diode:
        th_rows.append(out(f"{'Synchronous' if not buck else 'Low-side'} R_{{DS(on)}} at T_{{J}}", lw["rls"] * 1e3, "mΩ", 1,
                           "same line, low-side values"))
    th_rows += [
        out("Loss in the IC", p_ic_max, "W", 3, "P_{IC} = P_{cond} + P_{SW} + P_{gate} + P_{Q}"),
    ]
    if diode:
        th_rows.append(out("Rectifier diode loss", lw["ext"], "W", 3, "P_{D} = V_{D} · I_{OUT}"))
    th_rows += [
        out("Efficiency at V_{IN} nom, T_{A} 25 °C", eff_25 * 100, "%", 1, "η = P_{OUT} / (P_{OUT} + P_{IC} + P_{D} + P_{DCR})"),
        inp("rdsHS25"), inp("rdsLS25") if not diode else None, inp("rdsTHot"), inp("rthja"), inp("tjMax"),
    ]
    sections.append({"id": "thermo", "title": "Losses and junction temperature",
                     "rows": [x for x in th_rows if x is not None]})

    # device constants and models (folded)
    dev_keys = ["vinAbs", "iRated", "vref", "tonMin", "toffMin", "rdsHS", "rdsLS", "icl", "fMax", "fMin", "cinIC"]
    if vtab:
        dev_keys.remove("vref")
    if fixed:
        dev_keys = [k for k in dev_keys if k not in ("tonMin", "toffMin", "fMax", "fMin")]
    if "vinOpMin" in p:
        dev_keys.insert(0, "vinOpMin")
    if diode:
        dev_keys = [k for k in dev_keys if k != "rdsLS"] + ["vd"]
    if "dMax" in p:
        dev_keys.append("dMax")
    if "vswMax" in p:
        dev_keys.append("vswMax")
    has_loop = ctrl != "dcs"
    if not has_loop:
        loop_keys = []
    elif ctrl == "pcm_internal" or feat.get("comp") == "internal":
        loop_keys = ["gm", "ro", "rc", "cc", "cp", "slope", "intPole", "p8", "p9", "invRiNorm"]
        if ctrl == "pcm_internal":
            loop_keys += ["minOnValley", "pkvy"]
    else:
        loop_keys = ["gmea", "roea", "coea", "gmps"]
    sections.append({"id": "dev", "title": "Device constants", "fold": True, "rows": [inp(k) for k in dev_keys]})
    if loop_keys:
        sections.append({"id": "loopm", "title": "Loop model parameters", "fold": True, "rows": [inp(k) for k in loop_keys]})
    sections.append({"id": "therm", "title": "Loss model", "fold": True,
                     "rows": [inp(k) for k in ("taRating", "tsw", "qg", "iq")]})

    # -- loop --------------------------------------------------------------------------------------------
    f = dynamics.log_grid()
    cases = []
    eq_rows: list = []

    def tfun(vin):
        return lambda ff: control.loop(ctrl, p, feat, vin, fsw, ff, topo)

    for k in (CASES if has_loop else ()):
        t_loop, model = tfun(vins[k])(f)
        b = dynamics.bode(t_loop, f)
        z = dynamics.zout_curves(p, f, t_loop)
        q = model.get("Q3", model.get("Q"))
        cases.append({"k": k, "vin": vins[k], "D": model["D"], "fc": num(b["fc"]), "pm": num(b["pm"]),
                      "gm": num(b["gm"]), "valley": bool(model.get("valley", False)),
                      "subharmonic": q is not None and not math.isfinite(q),
                      "frhp": num(model.get("frhp", math.inf)),
                      "gain": arr(b["gain"]), "phase": arr(b["phase"]),
                      "zcl": arr(z["closed"] * 1e3), "zol": arr(z["open"] * 1e3)})
        if k == "nom":
            eq_rows = (pcm_internal if ctrl == "pcm_internal" else pcm).equations(model, fk) + [
                ["Crossover", "|T(f_{c})| = 0 dB", fk(b["fc"])],
                ["Phase margin", "∠T(f_{c})", f"{b['pm']:.1f}°" if math.isfinite(b["pm"]) else "—"],
            ]
    pms = [c["pm"] if c["pm"] is not None else -math.inf for c in cases] or [math.nan]
    fcs = [c["fc"] for c in cases if c["fc"] is not None]
    r["pmMin"] = min(pms)
    r["fcMin"] = min(fcs) if fcs else math.nan
    r["fcMax"] = max(fcs) if fcs else math.nan
    expression = (pcm_internal if ctrl == "pcm_internal" else pcm).EXPRESSION if has_loop else ""

    worst_k = CASES[int(np.argmin(pms))] if has_loop else "nom"
    step = (dynamics.load_step(p, tfun(vins[worst_k]), fsw, cases[CASES.index(worst_k)]["fc"] or math.nan, di)
            if has_loop else None)
    r["dvStep"] = abs(step["peak"]) if step else math.nan
    z_target = dv_tr / di * 1e3 if di > 0 else None
    for s in (sections if step else ()):
        if s["id"] == "cout":
            s["rows"].append(out("Load-step deviation (simulated)", r["dvStep"] * 1e3, "mV", 1,
                                 "from Z_{OUT,closed}(f) = Z_{OUT,open} / (1 + T); linear model",
                                 "ok" if r["dvStep"] <= dv_tr else "warn",
                                 hint=f"{di:g} A step at V_{{IN}} {worst_k}; see the load-step chart."))

    # -- checks ---------------------------------------------------------------------------------------------
    if buck and vtab:
        lo, hi = vtab["table"][0][0], vtab["table"][-1][0]
        check(ok(abs(verr) < 0.01), "Output voltage available",
              f"{vo:g} V {'is' if abs(verr) < 0.01 else 'is not'} one of this variant's settings ({lo:g} to {hi:g} V)"
              + ("." if abs(verr) < 0.01 else f"; nearest is {vset:g} V."))
        if p["vinMin"] < vo:
            check("warn", "Input below output", f"V_{{IN}} min {p['vinMin']:g} V is below V_{{OUT}}: the part runs in 100 % mode there.")
    elif buck:
        check(ok(vo <= 0.95 * p["vinMin"] and vo >= p["vref"]), "Output voltage in range",
              f"{vo:.3g} V; allowed {p['vref']:.3g} V to {0.95 * p['vinMin']:.3g} V at V_{{IN}} min.")
        check("ok" if p["vinMax"] <= p["vinAbs"] else "bad", "Input voltage within rating",
              f"V_{{IN}} max {p['vinMax']:.3g} V against {p['vinAbs']:g} V.")
        check(ok(io <= p["iRated"]), "Load within rating", f"{io:.3g} A of {p['iRated']:g} A.")
    elif topo == "boost":
        vsw = vo + tp.vrect(p, feat)
        rating = f"; switch sees {vsw:.3g} V of {p['vswMax']:g} V" if "vswMax" in p else ""
        check(ok(vo > p["vinMax"] and vsw <= p.get("vswMax", math.inf)), "Output voltage in range",
              f"{vo:.3g} V must exceed V_{{IN}} max {p['vinMax']:.3g} V{rating}.")
        check("ok" if p["vinMax"] <= p["vinAbs"] else "bad", "Input voltage within rating",
              f"V_{{IN}} max {p['vinMax']:.3g} V against {p['vinAbs']:g} V.")
        check(ok(io <= io_cap), "Load within current limit", f"{io:.3g} A; {io_cap:.3g} A available at V_{{IN}} min.")
    else:
        stress = p["vinMax"] + vo
        check("ok" if stress <= p["vinAbs"] else "bad", "IC voltage within rating",
              f"V_{{IN}} + |V_{{OUT}}| = {stress:.3g} V across the IC against {p['vinAbs']:g} V.")
        check(ok(vo >= p["vref"]), "Output voltage in range", f"|V_{{OUT}}| {vo:.3g} V; at least {p['vref']:g} V.")
        check(ok(io <= io_cap), "Load within current limit", f"{io:.3g} A; {io_cap:.3g} A available at V_{{IN}} min.")
    if "vinOpMin" in p:
        check(ok(p["vinMin"] >= p["vinOpMin"]), "Input above the operating minimum",
              f"V_{{IN}} min {p['vinMin']:g} V against {p['vinOpMin']:g} V (UVLO).")
    if "dMax" in p and not buck:
        check(ok(d_of["min"] <= p["dMax"] / 100), "Duty cycle below maximum",
              f"{d_of['min'] * 100:.1f} % at V_{{IN}} min against {p['dMax']:g} %.")
    toff_ok = toff == 0 or fsw <= r["fMaxToff"] * 1.001
    f_ok = fsw <= r["fMaxTon"] * 1.001 and toff_ok
    if ton > 0 or toff > 0:
        check("ok" if f_ok else "warn", "Constant frequency across V_{IN}" if f_ok else "Frequency foldback or pulse skipping",
            f"{fk(fsw)} against the on-time limit {fk(r['fMaxTon'], 0)}"
            + (f" and off-time limit {fk(r['fMaxToff'], 0)}." if toff > 0 else "."))
    if lc:
        pass  # the datasheet's L window (checked below) governs, not the ripple ratio
    elif "lStab" in r:
        check("ok" if p["Lder"] >= l_min else ("warn" if p["Lder"] >= r["lStab"] else "bad"), "Inductance",
              f"{p['Lder']:.3g} µH derated; needs {l_min:.3g} µH.")
    else:
        check("ok" if p["Lder"] >= 0.8 * l_min else "warn", "Inductance",
              f"{p['Lder']:.3g} µH derated; {l_min:.3g} µH gives K = {p['kind']:g}.")
    lim = r.get("ilMax", p["icl"])
    check(ok(ipk_max < lim), "Peak current below limit", f"{ipk_max:.3g} A peak; limit {lim:.3g} A.")
    if lc:
        check(ok(lo_l <= p["Lder"] <= hi_l and lo_c <= co_eff <= hi_c), "L and C_{OUT} in the stable range",
              f"{p['Lder']:g} µH and {co_eff:.3g} µF effective; datasheet allows {lo_l:g}–{hi_l:g} µH and {lo_c:g}–{hi_c:g} µF.")
    check(ok(co_eff >= co_req), "Output capacitance", f"{co_eff:.4g} µF effective; needs {co_req:.4g} µF.")
    check("ok" if v_ripple <= dv_rip else "warn", "Output ripple",
          f"{v_ripple * 1e3:.3g} mVpp against {dv_rip * 1e3:.3g} mVpp.")
    check(ok(p["cin"] >= cin_min), "Input capacitance", f"{p['cin']:.4g} µF; needs {cin_min:.4g} µF.")
    pm_st = "ok" if r["pmMin"] >= 45 else "warn" if r["pmMin"] >= 30 else "bad"
    if has_loop:
        check(pm_st, "Phase margin", f"Lowest {r['pmMin']:.0f}° across V_{{IN}}; aim for 45° or more."
            if math.isfinite(r["pmMin"]) else "No crossover found.")
    if not has_loop:
        pass
    elif buck:
        check("ok" if r["fcMax"] <= fsw / 5 else "warn", "Crossover below f_{SW}/5",
              f"Highest {fk(r['fcMax'])} against {fk(fsw / 5)}.")
    else:
        # the RHP zero moves with V_IN, so each case is held to its own limit
        worst = max(cases, key=lambda c: (c["fc"] or 0) / min(fsw / 5, (c["frhp"] or math.inf) / 3))
        lim_fc = min(fsw / 5, (worst["frhp"] or math.inf) / 3)
        check("ok" if (worst["fc"] or 0) <= lim_fc else "warn", "Crossover below f_{SW}/5 and f_{RHP}/3",
              f"V_{{IN}} {worst['k']}: {fk(worst['fc'])} against {fk(lim_fc)}.")
    if any(c["subharmonic"] for c in cases):
        check("bad", "Subharmonic oscillation risk", "Slope compensation is too weak for this L and duty cycle.")
    if step:
        check("ok" if r["dvStep"] <= dv_tr else "warn", "Load-step deviation",
            f"{r['dvStep'] * 1e3:.3g} mV simulated for {di:g} A against {dv_tr * 1e3:.3g} mV.")
    check("bad" if runaway or tj > p["tjMax"] else ("warn" if tj > p["tjMax"] - 10 else "ok"), "Junction temperature",
          "Thermal runaway at this ambient." if runaway
          else f"{tj:.0f} °C at {p['taMax']:g} °C ambient, {p_ic_max:.2f} W in the IC (R_{{DS(on)}} at T_{{J}}).")
    if not vtab:
        check("ok" if abs(verr) <= 1 else "warn", "Feedback divider", f"Sets {vset:.4g} V ({verr:+.2f} %).")
    if von is not None:
        check(ok(von <= p["vinMin"]), "UVLO turn-on", f"Starts at {von:.3g} V; V_{{IN}} min is {p['vinMin']:.3g} V.")

    n_ok = sum(c["status"] == "ok" for c in checks)
    tj_st = "bad" if runaway or tj > p["tjMax"] else "warn" if tj > p["tjMax"] - 10 else "ok"
    kpis = [
        {"label": "Output", "value": f"{'−' if topo == 'ibb' else ''}{vo:g} V · {io:g} A"},
        {"label": "f_{SW}", "value": fk(fsw, 0)},
        {"label": "L / C_{OUT}", "value": f"{p['L']:g} µH · {co_eff:.4g} µF"},
        *([{"label": "Crossover", "value": fk(r["fcMin"])},
           {"label": "Phase margin", "value": f"{r['pmMin']:.0f}°" if math.isfinite(r["pmMin"]) else "—", "status": pm_st},
           {"label": "Load step", "value": f"{r['dvStep'] * 1e3:.3g} mV", "status": "ok" if r["dvStep"] <= dv_tr else "warn"}]
          if has_loop else [{"label": "Control", "value": feat.get("control_label", "internal")}]),
        {"label": "Efficiency", "value": f"{eff_25 * 100:.1f} %"},
        {"label": "T_{J} max", "value": "runaway" if runaway else f"{tj:.0f} °C", "status": tj_st},
        {"label": "Checks", "value": f"{n_ok}/{len(checks)}",
         "status": "bad" if any(c["status"] == "bad" for c in checks) else
         "warn" if any(c["status"] == "warn" for c in checks) else "ok"},
    ]

    result: dict[str, Any] = {
        "preset": summary(pre), "topology": topo, "params": p,
        "sections": [{k: v for k, v in s.items() if v is not None} for s in sections],
        "fields": {**{k: FIELDS[k] for s in sections for row in s["rows"] if row["kind"] == "in" for k in [row["key"]]},
                   **{k: {**FIELDS[k], **v} for k, v in pre.get("field_overrides", {}).items() if k in FIELDS},
                   # the buck dropout hint does not apply to boost or inverting buck-boost
                   **({} if buck else {"vinMin": {**FIELDS["vinMin"],
                                                  "hint": "Sets the largest duty cycle and inductor current."}})},
        "checks": checks, "kpis": kpis,
        "scalars": {k: num(v) for k, v in scalars(r, ops).items()},
        "loop": {"f": arr(f), "cases": cases, "equations": eq_rows, "expression": expression,
                 "fsw": num(fsw), "zTarget": num(z_target), "frhp": num(r.get("frhp", math.inf))} if has_loop else None,
        "step": {"t": arr(step["t"]), "v": arr(step["v"]), "peak": num(step["peak"] * 1e3),
                 "tPeak": num(step["t_peak"] * 1e6), "settle": num(step["settle"] * 1e6), "di": di,
                 "case": worst_k, "limit": num(dv_tr * 1e3)} if step else None,
        "noLoop": None if has_loop else feat.get("no_loop_note", "This part has no published small-signal model."),
    }
    if not detail:
        return result

    # -- chart data -------------------------------------------------------------------------------------
    wave = {}
    vd = tp.vrect(p, feat)
    for k in CASES:
        op = ops[k]
        period = 1 / fsw * 1e6
        t_on = op["D"] * period
        on_v, off_v = {
            "buck": (vins[k] - io * rhs, -io * rls),
            "boost": (op["il"] * rhs, vo + vd),
            "ibb": (vins[k] - op["il"] * rhs, -(vo + vd)),
        }[topo]
        wave[k] = {"vin": vins[k], "D": op["D"], "ton": t_on * 1e3, "period": period, "ripple": op["ripple"],
                   "il_avg": op["il"],
                   "sw": [[i * period, on_v] for i in range(3)] + [[3 * period, on_v]],
                   "swLow": [[i * period + t_on, off_v] for i in range(3)],
                   "il": [[x, y] for i in range(3) for x, y in ((i * period, op["ivy"]), (i * period + t_on, op["ipk"]))]
                         + [[3 * period, op["ivy"]]]}
    imax = r["ioMax"] if not buck else p["iRated"]
    imax = max(min(imax, 4 * io) if not buck else imax, io)
    loads = np.linspace(0.05 * imax, imax, 40)
    eff_curves, therm_curves = {}, {}
    for k in CASES:
        eff_curves[k] = [[float(i), tp.solve_tj(topo, p, feat, vins[k], fsw, float(i), TA_EFF)[1]["eff"] * 100] for i in loads]
        therm_curves[k] = [[float(i), min(p["tjMax"] - tp.losses(topo, p, feat, vins[k], fsw, float(i), p["tjMax"])["pic"] * p["rthja"],
                                          p["taRating"])] for i in loads]
    loss_at_ta = {k: tjs[k][1] for k in CASES}
    parts = ("hs", "ls", "sw", "gate", "iq", "dcr")
    breakdown = {k: {n: loss_at_ta[k][n] for n in parts} for k in CASES}
    # frequency window over the input range the part (and topology) allows
    if buck:
        drop = io * (rhs + rdc)
        v0, v1 = vo + drop + 0.05, max(p["vinAbs"], p["vinMax"])
    elif topo == "boost":
        v0, v1 = max(0.5, 0.5 * p["vinMin"]), min(vo * 0.98, p["vinAbs"])
    else:
        v0, v1 = max(0.5, 0.5 * p["vinMin"]), max(p["vinAbs"] - vo, p["vinMax"])
    vv = np.linspace(v0, v1, 120)
    if buck:
        win_ton = [[float(v), min(vo / (v * ton) / 1e3, f_max * 1.2 / 1e3)] for v in vv] if ton > 0 else []
        win_toff = ([[float(v), min(max(0.0, (v - drop - vo) / ((v - drop) * toff) / 1e3), f_max * 1.2 / 1e3)] for v in vv]
                    if toff > 0 else [])
    else:
        win_ton = [[float(v), min(tp.duty(topo, p, feat, float(v)) / ton / 1e3, f_max * 1.2 / 1e3)] for v in vv] if ton > 0 else []
        win_toff = ([[float(v), min((1 - tp.duty(topo, p, feat, float(v))) / toff / 1e3, f_max * 1.2 / 1e3)] for v in vv]
                    if toff > 0 else [])
    # operating map: T_J over V_IN × I_OUT at the max ambient
    mv = np.linspace(max(p["vinMin"] * 0.9, vo * 1.05) if buck else p["vinMin"] * 0.9,
                     min(p["vinAbs"], p["vinMax"] * 1.1) if topo != "boost" else min(p["vinMax"] * 1.1, vo * 0.95), 14)
    mi = np.linspace(imax / 14, imax, 14)
    tj_map = [[i, j, num(tp.solve_tj(topo, p, feat, float(a), fsw, float(b), p["taMax"])[0])]
              for i, a in enumerate(mv) for j, b in enumerate(mi)]

    result.update({
        "waves": wave,
        "efficiency": eff_curves, "thermal": therm_curves, "breakdown": breakdown,
        "lossTable": {k: {n: num(v) for n, v in loss_at_ta[k].items()} for k in CASES},
        "window": {"ton": win_ton, "toff": win_toff, "fsw": num(fsw / 1e3), "vinMin": p["vinMin"],
                   "vinMax": p["vinMax"], "fMax": p["fMax"]},
        "opmap": {"vin": arr(mv), "iout": arr(mi), "tj": tj_map, "tjMax": p["tjMax"]},
        "bom": bom(pre, topo, p, r, fsw, ops, isat),
        "schematic": schematic_values(pre, topo, p, r),
        # what a library part must meet (the parts picker filters on these)
        "needs": {"lMin": num(l_min), "lMax": num(max(2.2 * l_min, p["L"])), "ipk": num(ipk_max), "isat": num(isat),
                  "irms": num(max(o["irms"] for o in ops.values())), "coReq": num(co_req),
                  "vCout": num(vo), "vCin": num(p["vinMax"]), "coutRms": num(max(o["cout_rms"] for o in ops.values()))},
        "taMax": p["taMax"], "tjMax": p["tjMax"], "iRated": imax, "taEff": TA_EFF,
    })
    return result


def scalars(r: dict, ops: dict) -> dict:
    return {"pmMin": r["pmMin"], "fcMin": r["fcMin"], "fcMax": r["fcMax"], "dvStep": r["dvStep"] * 1e3,
            "effNom": r["effNom"] * 100, "tj": r["tj"], "pIcMax": r["pIcMax"], "vRipple": r["vRipple"] * 1e3,
            "coEff": r["coEff"], "ipkMax": max(o["ipk"] for o in ops.values()), "fsw": r["fsw"] / 1e3,
            "voutSet": r["voutSet"]}


SCALARS = {
    "pmMin": ("Lowest phase margin", "°"), "fcMin": ("Lowest crossover", "Hz"), "fcMax": ("Highest crossover", "Hz"),
    "dvStep": ("Load-step deviation", "mV"), "effNom": ("Efficiency at V_{IN} nom", "%"),
    "tj": ("Junction temperature", "°C"), "pIcMax": ("IC loss (worst V_{IN})", "W"),
    "vRipple": ("Output ripple", "mVpp"), "coEff": ("Effective C_{OUT}", "µF"),
    "ipkMax": ("Inductor peak current", "A"), "fsw": ("Switching frequency", "kHz"), "voutSet": ("Set V_{OUT}", "V"),
}


def bom(pre: dict, topo: str, p: dict, r: dict, fsw: float, ops: dict, isat: float) -> list[list[str]]:
    feat = pre["features"]
    vo_rating = p["vout"] + (p["vinMax"] if topo == "ibb" else 0)
    worst_cout = max(o["cout_rms"] for o in ops.values())
    rows = [
        ["CIN", "Input bulk capacitor", f"{p['cin']:g} µF", f"≥ {p['vinMax']:g} V", f"I_{{rms}} {r['icin']:.2f} A"],
        *([["CHF", "Input high-frequency capacitors", feat["cin_hf"], f"≥ {p['vinMax']:g} V", "Close to the VIN/PGND pins"]]
          if feat.get("cin_hf") else []),
        ["COUT", "Output capacitance",
         " + ".join(x for x in (f"{p['coCer']:g} µF ceramic" if p["coCer"] else "",
                                f"{p['coEl']:g} µF bulk ({p['esr']:g} mΩ)" if p["coEl"] else "") if x) or "—",
         f"≥ {p['vout']:g} V", f"I_{{rms}} {worst_cout:.3f} A"],
        ["L", "Inductor", f"{p['L']:g} µH", "",
         f"I_{{sat}} ≥ {isat:.2f} A, I_{{rms}} {max(o['irms'] for o in ops.values()):.2f} A, DCR {p['dcr']:g} mΩ"],
    ]
    if feat.get("rectifier") == "diode":
        rows.append(["D1", "Schottky rectifier", "", f"≥ {vo_rating:.3g} V",
                     f"I_{{avg}} {p['iout']:g} A, I_{{pk}} {max(o['ipk'] for o in ops.values()):.2f} A, "
                     f"P {p.get('vd', 0) * p['iout']:.2f} W"])
    rows += [
        *([["RT", "Frequency set", f"{p['rt']:g} kΩ", "1 %", f"f_{{SW}} {fk(fsw)}"]]
          if feat["rt"]["model"] not in ("direct", "fixed") else []),
    ]
    if "rset" in r:
        rows.append(["RSET", "Output voltage select (VSET to GND)",
                     "0 Ω (GND)" if r["rset"] == 0 else f"{r['rset'] / 1e3:g} kΩ", "1 %, ±200 ppm/°C",
                     f"V_{{OUT}} {r['voutSet']:g} V"])
    else:
        rows += [["RFBT", "Feedback top", f"{p['rfbt']:g} kΩ", "1 %", ""],
                 ["RFBB", "Feedback bottom", f"{p['rfbb']:g} kΩ", "1 %", f"V_{{OUT}} {r['voutSet']:.4g} V"]]
    if p.get("cff"):
        rows.append(["CFF", "Feedforward capacitor", f"{p['cff']:g} pF", f"≥ {p['vout']:g} V", ""])
    if (pre["control"] == "pcm_internal" or feat.get("comp") == "internal") and p.get("rff"):
        rows.append(["RFF", "Feedforward resistor", f"{p['rff']:g} kΩ", "", ""])
    if feat.get("comp") == "external":
        rows += [["R3", "Compensation resistor", f"{p['r3']:g} kΩ", "1 %", ""],
                 ["C1", "Compensation capacitor", f"{p['c1']:g} nF", "", ""]]
        if p.get("c2"):
            rows.append(["C2", "High-frequency pole capacitor", f"{p['c2']:g} pF", "", ""])
    if feat.get("slope_comp"):
        rows.append(["RSC", "Slope compensation", f"{p['rsc']:g} kΩ", "1 %", ""])
    if feat.get("soft_start"):
        rows.append(["CSS", "Soft-start capacitor", f"{p['css']:g} nF", "", f"t_{{SS}} {r['tss']:.2f} ms"])
    if r.get("von") is not None:
        rows += [["RENT", "EN divider top", f"{p['rent']:g} kΩ", "1 %", "Optional: tie EN to VIN"],
                 ["RENB", "EN divider bottom", f"{p['renb']:g} kΩ", "1 %", f"UVLO on {r['von']:.3g} V / off {r['voff']:.3g} V"]]
    rows += [list(x) for x in feat.get("fixed_parts", [])]
    return rows


def schematic_values(pre: dict, topo: str, p: dict, r: dict) -> dict:
    """Labels for the schematic drawing: which parts exist and their values."""
    feat = pre["features"]
    ext = feat.get("comp") == "external"
    cout = " + ".join(x for x in (f"{p['coCer']:g} µF" if p["coCer"] else "", f"{p['coEl']:g} µF" if p["coEl"] else "") if x)
    v = {
        "part": pre.get("ic_label", pre["name"]), "topology": topo, "vout": f"{'−' if topo == 'ibb' else ''}{p['vout']:g} V",
        "vin": f"{p['vinMin']:g}–{p['vinMax']:g} V",
        "cin": f"{p['cin']:g} µF", "l": f"{p['L']:g} µH", "cout": cout or "—",
        "rt": f"{p['rt']:g} kΩ" if feat["rt"]["model"] not in ("direct", "fixed") else None, "rfbt": None if "rset" in r else f"{p['rfbt']:g} kΩ",
        "rfbb": None if "rset" in r else f"{p['rfbb']:g} kΩ",
        "rset": ("GND" if r["rset"] == 0 else f"{r['rset'] / 1e3:g} kΩ") if "rset" in r else None,
        "rent": f"{p['rent']:g} kΩ" if feat.get("uvlo") else None,
        "renb": f"{p['renb']:g} kΩ" if feat.get("uvlo") else None,
        "cff": f"{p['cff']:g} pF" if p.get("cff") else None,
        "r3": f"{p['r3']:g} kΩ" if ext else None, "c1": f"{p['c1']:g} nF" if ext else None,
        "c2": f"{p['c2']:g} pF" if ext and p.get("c2") else None,
        "rsc": f"{p['rsc']:g} kΩ" if feat.get("slope_comp") else None,
        "css": f"{p['css']:g} nF" if feat.get("soft_start") else None,
        "diode": feat.get("rectifier") == "diode",
    }
    return v
