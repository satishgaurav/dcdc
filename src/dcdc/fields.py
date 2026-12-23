"""Input field specs: label, unit, step and limits for every design parameter the UI can edit.

Formulas and labels use a small markup the web UI renders: ``V_{OUT}`` is a subscript, ``x^{2}`` a superscript.
"""
from __future__ import annotations


def F(label: str, unit: str = "", step: float | str = "any", lo: float | None = None, hi: float | None = None,
      hint: str = "", slider: tuple[float, float, float] | None = None) -> dict:
    return {"label": label, "unit": unit, "step": step, "min": lo, "max": hi, "hint": hint,
            "slider": list(slider) if slider else None}


FIELDS: dict[str, dict] = {
    # specification
    "vinNom": F("Nominal input voltage", "V", 0.1, 0),
    "vinMax": F("Maximum input voltage", "V", 0.1, 0),
    "vinMin": F("Minimum input voltage", "V", 0.1, 0, hint="Above V_{OUT} plus dropout, I_{OUT}·(R_{DS,HS} + DCR)."),
    "vout": F("Output voltage", "V", 0.01, 0),
    "iout": F("Maximum output current", "A", 0.1, 0),
    "ripPct": F("Output ripple", "%", 0.1, 0),
    "dvPct": F("Load-step deviation", "%", 0.1, 0, hint="± change on V_{OUT} during the load step."),
    "ioh": F("Load step high level", "A", 0.1, 0),
    "iol": F("Load step low level", "A", 0.1, 0),
    "taMax": F("Maximum ambient temperature", "°C", 1),
    # frequency
    "fsw": F("Target switching frequency", "kHz", 10, 0),
    "rt": F("RT chosen", "kΩ", 0.1, 0),
    # inductor
    "kind": F("Ripple ratio K", "×I_{OUT}", 0.05, 0.02, 1.5, slider=(0.05, 0.8, 0.01)),
    "L": F("L chosen", "µH", 0.01, 0),
    "Lder": F("L after derating", "µH", 0.01, 0, hint="From the inductor's current and temperature curves."),
    "dcr": F("Inductor DCR", "mΩ", 0.1, 0),
    # output capacitor
    "coCer": F("Ceramic C_{OUT}", "µF", 1, 0),
    "coCerDer": F("Ceramic DC-bias derating", "%", 1, 0, 95),
    "coEl": F("Electrolytic / polymer C_{OUT}", "µF", 1, 0, hint="0 if none."),
    "coElDer": F("Electrolytic derating", "%", 1, 0, 95),
    "esr": F("Electrolytic / polymer ESR", "mΩ", 0.1, 0),
    # feedforward
    "rff": F("R_{FF}", "kΩ", 0.1, 0),
    "cff": F("C_{FF}", "pF", 1, 0, hint="0 for none."),
    # slope compensation / external compensation
    "rsc": F("R_{SC} chosen", "kΩ", 1, 1),
    "seK": F("Slope compensation k", "× m_{2}", 0.05, 0, 3, slider=(0, 2, 0.05),
             hint="S_{e} = k × the inductor down-slope; 0.5 removes subharmonic oscillation at any duty cycle."),
    "fco": F("Target crossover", "kHz", 1, 0.1, hint="Start near f_{SW}/10."),
    "r3": F("R3 (R_{COMP}) chosen", "kΩ", 0.01, 0.001),
    "c1": F("C1 (C_{COMP}) chosen", "nF", 0.1, 0.001),
    "c2": F("C2 (C_{HF}) chosen", "pF", 1, 0, hint="Optional, 0 for none."),
    # input capacitor
    "cinRipPct": F("Input ripple target", "%", 0.1, 0),
    "cin": F("C_{IN} chosen (bulk)", "µF", 1, 0),
    # UVLO
    "vStart": F("Start voltage (V_{IN} rising)", "V", 0.05, 0),
    "vStop": F("Stop voltage (V_{IN} falling)", "V", 0.05, 0),
    "rent": F("R_{ENT} (top)", "kΩ", 0.1, 0.001, hint="Tie EN to V_{IN} if you don't need a custom UVLO."),
    "renb": F("R_{ENB} (bottom) chosen", "kΩ", 0.1, 0.001),
    # feedback divider
    "rfbt": F("R_{FBT} (top)", "kΩ", 0.1, 0.001),
    "rfbb": F("R_{FBB} chosen", "kΩ", 0.01, 0.001),
    # soft-start
    "css": F("C_{SS}", "nF", 1, 0),
    # device constants
    "vinOpMin": F("Min operating V_{IN} (UVLO)", "V", 0.01),
    "vinAbs": F("Max recommended V_{IN}", "V"),
    "iRated": F("Rated output current", "A"),
    "vref": F("Feedback reference", "V", 0.001),
    "tonMin": F("Minimum on-time (max)", "ns"),
    "toffMin": F("Minimum off-time", "ns", hint="0 if the datasheet gives none."),
    "rdsHS": F("High-side R_{DS(on)} (hot, max)", "mΩ"),
    "rdsLS": F("Low-side R_{DS(on)} (hot, max)", "mΩ"),
    "icl": F("High-side current limit (min)", "A", 0.1),
    "fMax": F("Max switching frequency", "kHz"),
    "fMin": F("Min switching frequency", "kHz"),
    "cinIC": F("C_{IN} required by the IC", "µF"),
    "vd": F("Rectifier diode forward drop", "V", 0.05, 0),
    "dMax": F("Maximum duty cycle (min spec)", "%", 1, 0, 100),
    "vswMax": F("Switch voltage rating", "V"),
    "etaEst": F("Estimated efficiency η", "", 0.01, 0.3, 1, hint="Sizes the inductor current, as the datasheet does."),
    "rdsHS25": F("High-side R_{DS(on)} at 25 °C (typ)", "mΩ", 0.1, 0),
    "rdsLS25": F("Low-side R_{DS(on)} at 25 °C (typ)", "mΩ", 0.1, 0),
    "rdsTHot": F("Temperature of the hot R_{DS(on)}", "°C", 1, 26,
                 hint="R_{DS(on)} runs on a straight line from the 25 °C typical to the hot maximum."),
    # internal-compensation loop model (LM61460 workbook)
    "gm": F("Error amp g_{m}", "µS"),
    "ro": F("Error amp R_{O}", "MΩ"),
    "rc": F("Internal R_{COMP}", "MΩ", 0.01),
    "cc": F("Internal C_{COMP}", "pF"),
    "cp": F("Internal C_{P}", "pF", 0.01),
    "slope": F("Slope comp / I_{rated}", "", 0.01),
    "intPole": F("Internal EA pole", "kHz"),
    "p8": F("FB filter pole", "kHz"),
    "p9": F("Parasitic FB pole", "kHz"),
    "minOnValley": F("On-time for valley mode", "ns"),
    "pkvy": F("Peak/valley gain ratio", "", 0.01),
    "invRiNorm": F("1/R_{i} normalized", "S", 0.001),
    # external-compensation loop model
    "gmea": F("Error amp g_{m,ea}", "µS"),
    "roea": F("Error amp R_{O,ea}", "MΩ", 0.1),
    "coea": F("Error amp output capacitance", "pF", hint="Not in the datasheet; 20 pF is typical for TI g_{m} amplifiers."),
    "gmps": F("Power-stage g_{m,ps} (COMP to I_{SW})", "S"),
    # thermal / loss model
    "rthja": F("R_{θJA} of the board", "°C/W", 0.1),
    "tjMax": F("Junction limit", "°C"),
    "taRating": F("Ambient rating", "°C"),
    "tsw": F("Switching transition time", "ns", 0.5, hint="Rise + fall time of the switch node."),
    "qg": F("Gate and bias charge per cycle", "nC", 0.5),
    "iq": F("Quiescent current", "mA", 0.1),
}
