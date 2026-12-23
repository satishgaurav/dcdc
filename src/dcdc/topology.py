"""Steady-state currents and voltages per topology: buck, boost and inverting buck-boost (IBB), in CCM.

V_OUT is entered as a magnitude for the inverting buck-boost. "Switch" is the FET that charges the inductor
(high side in a buck or IBB, low side in a boost); the "rectifier" is the synchronous FET or the diode.
"""
from __future__ import annotations

import math

TOPOLOGIES = {"buck": "Buck", "boost": "Boost", "ibb": "Inverting buck-boost"}


def rds(p: dict, which: str, tj: float | None) -> float:
    """R_DS(on) in Ω at the junction temperature: a straight line from the 25 °C typical to the hot maximum.
    tj None means the hot maximum (the conservative value the loss model was calibrated with)."""
    hot = p["rdsHS"] if which == "hs" else p["rdsLS"]
    cold = p.get("rdsHS25" if which == "hs" else "rdsLS25", hot)
    t_hot = p.get("rdsTHot", 125.0)
    if tj is None or t_hot <= 25:
        return hot / 1e3
    return max(0.0, cold + (hot - cold) * (tj - 25) / (t_hot - 25)) / 1e3


def vrect(p: dict, feat: dict) -> float:
    """Forward drop of a diode rectifier (0 for a synchronous FET, whose drop is counted as conduction loss)."""
    return p.get("vd", 0.0) if feat.get("rectifier") == "diode" else 0.0


def duty(topo: str, p: dict, feat: dict, vin: float) -> float:
    vo, vd = p["vout"], vrect(p, feat)
    if topo == "buck":
        return min(vo / vin, 0.999)
    if topo == "boost":
        return min(max((vo + vd - vin) / (vo + vd), 0.0), 0.999)
    if topo == "ibb":
        return min((vo + vd) / (vin + vo + vd), 0.999)
    raise ValueError(f"unknown topology {topo!r}")


def il_avg(topo: str, p: dict, feat: dict, vin: float, io: float) -> float:
    """Average inductor current. Boost and IBB use the datasheet method: input power from an efficiency estimate."""
    if topo == "buck":
        return io
    eta = p.get("etaEst", 0.9) or 0.9
    iin = p["vout"] * io / (eta * vin)
    return iin if topo == "boost" else iin + io


def op_point(topo: str, p: dict, feat: dict, vin: float, fsw: float, io: float | None = None) -> dict:
    io = p["iout"] if io is None else io
    vo, ld = p["vout"], p["Lder"] * 1e-6
    d = duty(topo, p, feat, vin)
    il = il_avg(topo, p, feat, vin, io)
    if topo == "buck":
        ripple = vo * (vin - vo) / (vin * ld * fsw) if vin > vo else 0.0
        sn = (vin - vo) / ld
    else:
        ripple = vin * d / (ld * fsw)
        sn = vin / ld
    irms = math.sqrt(il ** 2 + ripple ** 2 / 12)
    if topo == "buck":
        cin_rms = io * math.sqrt(d * (1 - d))
        cout_rms = ripple / math.sqrt(12)
        vsw = vin
        crit = ripple / 2
    else:
        cin_rms = ripple / math.sqrt(12) if topo == "boost" else il * math.sqrt(d * (1 - d))
        cout_rms = io * math.sqrt(d / (1 - d))
        vsw = vo + vrect(p, feat) + (vin if topo == "ibb" else 0.0)
        crit = ripple / 2 * (1 - d)
    return {"vin": vin, "D": d, "il": il, "ripple": ripple, "irms": irms, "ipk": il + ripple / 2,
            "ivy": il - ripple / 2, "sw_rms": irms * math.sqrt(d), "rect_rms": irms * math.sqrt(1 - d),
            "cin_rms": cin_rms, "cout_rms": cout_rms, "vsw": vsw, "sn": sn, "io_crit": crit,
            "iomin": 0.25 * p["iRated"] - ripple / 2}


def vout_ripple(topo: str, op: dict, io: float, fsw: float, cout_uf: float, esr_mohm: float) -> float:
    """Peak-to-peak output ripple: capacitive part plus ESR part."""
    if cout_uf <= 0:
        return math.inf
    c = cout_uf * 1e-6
    if topo == "buck":
        return op["ripple"] / (8 * fsw * c) + op["ripple"] * esr_mohm / 1e3
    return io * op["D"] / (fsw * c) + op["ripple"] * esr_mohm / 1e3


def io_max(topo: str, p: dict, feat: dict, vin: float, fsw: float, icl: float) -> float:
    """Output current available before the switch current limit, at this input voltage."""
    op = op_point(topo, p, feat, vin, fsw)
    head = icl - op["ripple"] / 2
    if topo == "buck":
        return head
    eta = p.get("etaEst", 0.9) or 0.9
    if topo == "boost":
        return vin * head * eta / p["vout"]
    return head * vin * eta / (vin * eta + p["vout"])  # IL = Io (1 + Vo / (η Vin))


def losses(topo: str, p: dict, feat: dict, vin: float, fsw: float, io: float, tj: float | None = None) -> dict:
    """Loss breakdown in W. tj sets R_DS(on); None uses the hot maximum."""
    vo, rdc = p["vout"], p["dcr"] / 1e3
    rhs, rls = rds(p, "hs", tj), rds(p, "ls", tj)
    if topo == "buck":
        # the duty cycle that covers the resistive drops (as calibrated against the LM61460 curves)
        d = min(1.0, (vo + io * (rls + rdc)) / max(vin - io * (rhs - rls), 1e-9))
        op = op_point(topo, p, feat, vin, fsw, io)
        irms = op["irms"]
        hs, ls = irms ** 2 * d * rhs, irms ** 2 * (1 - d) * rls
        sw_i = io
    else:
        # the inductor current depends on the efficiency being computed: start from η_est, then iterate
        q = dict(p)
        for _ in range(4):
            op = op_point(topo, q, feat, vin, fsw, io)
            d, irms = op["D"], op["irms"]
            hs = irms ** 2 * d * rhs
            ls = vrect(p, feat) * io if feat.get("rectifier") == "diode" else irms ** 2 * (1 - d) * rls
            sw_i = op["il"]
            p_tot = (hs + ls + 0.5 * op["vsw"] * sw_i * p["tsw"] * 1e-9 * fsw + vin * p["qg"] * 1e-9 * fsw
                     + vin * p["iq"] * 1e-3 + irms ** 2 * rdc)
            q["etaEst"] = vo * io / (vo * io + p_tot) if io > 0 else 1.0
    sw = 0.5 * op["vsw"] * sw_i * p["tsw"] * 1e-9 * fsw
    gate = vin * p["qg"] * 1e-9 * fsw
    iq = vin * p["iq"] * 1e-3
    dcr = irms ** 2 * rdc
    # a diode rectifier sits outside the IC: its loss counts against efficiency, not the junction
    ext = ls if feat.get("rectifier") == "diode" else 0.0
    pic = hs + sw + gate + iq + (ls - ext)
    pout = vo * io
    return {"D": d, "hs": hs, "ls": ls, "sw": sw, "gate": gate, "iq": iq, "dcr": dcr, "pic": pic, "ext": ext,
            "pout": pout, "eff": pout / (pout + pic + ext + dcr) if pout > 0 else 0.0,
            "rhs": rhs, "rls": rls}


def solve_tj(topo: str, p: dict, feat: dict, vin: float, fsw: float, io: float, ta: float) -> tuple[float, dict]:
    """T_J = T_A + P_IC(T_J) · R_θJA, by fixed-point iteration (R_DS(on) rises with T_J).
    Returns (inf, losses at the junction limit) if the loop runs away."""
    tj = ta
    for _ in range(60):
        loss = losses(topo, p, feat, vin, fsw, io, tj)
        nxt = ta + loss["pic"] * p["rthja"]
        if nxt > 500:
            return math.inf, losses(topo, p, feat, vin, fsw, io, p["tjMax"])
        if abs(nxt - tj) < 0.01:
            return nxt, losses(topo, p, feat, vin, fsw, io, nxt)
        tj = nxt
    return tj, loss
