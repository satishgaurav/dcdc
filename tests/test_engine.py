"""Engine tests pinned to reference numbers: TI's LM61460 Design Tool workbook and the TPS7H4003-SEP datasheet
design example (SLVSG41 section 8.2)."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from powerstage import control, dynamics, eseries
from powerstage.analysis import analyze, rt_to_fsw
from powerstage.presets import defaults, preset, presets
from powerstage.server.app import create_app
from powerstage.studies import monte_carlo, sweep


def row(res: dict, label_start: str) -> dict:
    for s in res["sections"]:
        for r in s["rows"]:
            if r["kind"] != "in" and r["label"].startswith(label_start):
                return r
    raise KeyError(label_start)


def check(res: dict, title: str) -> dict:
    return next(c for c in res["checks"] if c["title"].startswith(title))


# -- E-series -----------------------------------------------------------------------------------------

def test_eseries():
    assert eseries.nearest(33.20582) == 33.2
    assert eseries.nearest(47.805) == 47.5
    assert eseries.nearest(25.0) == 24.9
    assert eseries.nearest(12.8, eseries.E12) == 12
    assert eseries.next_up(3.9993) == 4.7
    assert math.isnan(eseries.nearest(-1))


# -- LM61460: TI workbook -----------------------------------------------------------------------------

# (gain dB, phase deg) at 1 Hz, 10 Hz ... 1 MHz from the workbook's Case1 (VIN 8 V) and Case3 (VIN 16 V) sheets
LM_REF = {
    8: [(85.66, 173.52), (82.13, 131.25), (64.60, 92.94), (43.85, 71.00), (14.36, 51.85), (-7.56, -9.28), (-85.65, -332.54)],
    16: [(85.66, 173.52), (82.13, 131.25), (64.60, 92.95), (43.85, 71.10), (14.38, 52.84), (-6.61, -4.76), (-85.42, -336.02)],
}


@pytest.mark.parametrize("vin", [8, 16])
def test_lm61460_loop_matches_workbook(vin):
    p = defaults("lm61460")
    feat = preset("lm61460")["features"]
    fsw = rt_to_fsw(feat, p["rt"])
    assert fsw == pytest.approx(400069.19, rel=1e-6)
    f = dynamics.log_grid(1, 1e7, 40)
    t, _ = control.loop("pcm_internal", p, feat, vin, fsw, f)
    b = dynamics.bode(t, f)
    for k, (g, ph) in enumerate(LM_REF[vin]):
        assert b["gain"][k * 40] == pytest.approx(g, abs=0.01)
        assert b["phase"][k * 40] == pytest.approx(ph, abs=0.02)


def test_lm61460_calculator_values():
    res = analyze({"preset": "lm61460"})
    assert row(res, "R_{T} for target")["value"] == [pytest.approx(33.2058, abs=1e-3), 33.2]
    assert row(res, "L for ripple")["value"] == pytest.approx(3.0382, abs=1e-3)
    assert row(res, "L to avoid")["value"] == pytest.approx(3.9993, abs=1e-3)
    assert row(res, "C for load step (C01)")["value"] == pytest.approx(89.106, abs=0.01)
    assert row(res, "C for stability (C03)")["value"] == pytest.approx(66.829, abs=0.01)
    assert row(res, "R_{ENB} for start")["value"] == [pytest.approx(47.805, abs=0.01), 47.5]
    assert row(res, "R_{FBB} calculated")["value"] == [pytest.approx(25.0), 24.9]
    assert row(res, "Turn-on voltage")["value"] == pytest.approx(4.48365, abs=1e-4)
    nom = next(c for c in res["loop"]["cases"] if c["k"] == "nom")
    assert nom["fc"] == pytest.approx(45.4e3, rel=0.02)
    assert nom["pm"] == pytest.approx(48.1, abs=0.5)


def test_lm61460_thermal_matches_datasheet_curves():
    """Max ambient at full load against datasheet Fig. 32 (400 kHz) and Fig. 33 (2.1 MHz), VOUT 5 V, 25 °C/W."""
    from powerstage.analysis import losses
    p = defaults("lm61460")
    # points read off the two figures: (VIN, fsw, IOUT, max ambient °C)
    pts = [(13.5, 400e3, 5, 110), (13.5, 400e3, 6, 94.5), (24, 400e3, 6, 93), (24, 400e3, 4.5, 114.5),
           (13.5, 2.1e6, 4, 110), (13.5, 2.1e6, 6, 75), (24, 2.1e6, 5, 82), (24, 2.1e6, 3, 112)]
    for vin, fsw, io, ta_ref in pts:
        ta = p["tjMax"] - losses(p, vin, fsw, io)["pic"] * p["rthja"]
        assert ta == pytest.approx(ta_ref, abs=4)


# -- TPS7H4003-SEP: datasheet design example ---------------------------------------------------------

def test_tps7h4003_datasheet_example():
    res = analyze({"preset": "tps7h4003", "params": {"vinMax": 5, "Lder": 0.9, "L": 0.9, "rt": 166.13}})
    # RT for 500 kHz (Eq. 4) and the 165 kΩ check point of the electrical table
    assert row(res, "R_{T} for target")["value"][0] == pytest.approx(166.1, abs=0.3)
    assert row(res, "L for ripple")["value"] == pytest.approx(0.889, abs=0.002)  # "0.9 µH"
    assert row(res, "Ripple current")["value"][0] == pytest.approx(1.78, abs=0.01)  # "1.8 A"
    assert row(res, "C for load step")["value"] == pytest.approx(720, abs=0.5)  # Eq. 27: 720 µF
    assert row(res, "C for ripple")["value"] == pytest.approx(22.2, abs=0.3)  # Eq. 28: 22.5 µF with 1.8 A
    assert row(res, "R_{FBB} calculated")["value"][0] == pytest.approx(15.32, abs=0.01)
    assert row(res, "R3 for target")["value"][0] == pytest.approx(8.66, abs=0.02)  # 8.66 kΩ at f_co 30 kHz
    assert row(res, "C1 to cancel")["value"][0] == pytest.approx(12.3, abs=0.6)  # "12 nF"
    assert row(res, "Estimated input ripple")["value"] == pytest.approx(11.4, abs=0.1)  # 11.4 mV
    assert row(res, "Soft-start time")["value"] == pytest.approx(1.936, abs=0.01)  # "about 2 ms" with 10 nF
    # UVLO with the example's 10 kΩ / 3.4 kΩ: about 4.4 V start, 4.3 V stop
    assert row(res, "Turn-on voltage")["value"] == pytest.approx(4.43, abs=0.01)
    assert row(res, "Turn-off voltage")["value"] == pytest.approx(4.28, abs=0.01)
    # R1 from Eq. 2 for a 4.5 V start, then R2 from Eq. 3 put the start back at 4.5 V
    r1 = row(res, "R1 (EN top)")["value"][0]
    r2 = row(res, "R2 (EN bottom)")["value"][0]
    res2 = analyze({"preset": "tps7h4003", "params": {"rent": r1, "renb": r2}})
    assert row(res2, "Turn-on voltage")["value"] == pytest.approx(4.5, abs=0.005)
    assert row(res2, "Turn-off voltage")["value"] == pytest.approx(4.3, abs=0.005)


def test_tps7h4003_loop_crosses_near_target():
    """R3 from Eq. 19 aims at 30 kHz; the 2 mF / 2 mΩ bank's ESR zero (40 kHz), which Eq. 19 ignores, lifts the
    gain near crossover, so the model crosses a little higher."""
    res = analyze({"preset": "tps7h4003"})
    for c in res["loop"]["cases"]:
        assert 28e3 < c["fc"] < 50e3
        assert c["pm"] > 45
    assert res["step"]["peak"] < 0  # a load increase pulls VOUT down


def test_rt_models_invert():
    for pid in presets():
        feat = preset(pid)["features"]
        if feat["rt"]["model"] in ("direct", "fixed"):
            continue
        from powerstage.analysis import fsw_to_rt
        assert rt_to_fsw(feat, fsw_to_rt(feat, 450e3)) == pytest.approx(450e3)


# -- dynamics -----------------------------------------------------------------------------------------

def test_load_step_settles_to_closed_loop_dc_impedance():
    p = defaults("lm61460")
    feat = preset("lm61460")["features"]
    fsw = rt_to_fsw(feat, p["rt"])
    s = dynamics.load_step(p, lambda ff: control.loop("pcm_internal", p, feat, 12, fsw, ff), fsw, 45e3, 2.0)
    # the capacitor alone would droop 2 A / (2π · 45 kHz · 88 µF) ≈ 80 mV; the loop answers within that order
    assert -0.15 < s["peak"] < -0.02
    assert abs(s["v"][-1]) < 0.2 * abs(s["peak"] * 1e3)


def test_every_preset_analyses_and_is_json_safe():
    client = TestClient(create_app(web_dist=None))
    for pid in presets():
        r = client.post("/api/analyze", json={"preset": pid, "params": {}})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["sections"] and body["checks"]
        if body["loop"] is None:  # internally compensated part without a small-signal model
            assert body["noLoop"]
            continue
        assert all(np.isfinite([x for x in body["loop"]["cases"][0]["gain"] if x is not None]))


def test_api_errors_are_422():
    client = TestClient(create_app(web_dist=None))
    assert client.post("/api/analyze", json={"preset": "nope"}).status_code == 422
    assert client.post("/api/sweep", json={"design": {"preset": "lm61460"}, "key": "nope", "start": 1, "stop": 2}).status_code == 422


def test_sweep_and_monte_carlo():
    sw = sweep({"preset": "lm61460", "params": {}}, "cff", 0, 100, 6)
    pm = sw["series"]["pmMin"]
    assert len(pm) == 6 and pm[-1] != pm[0]
    mc = monte_carlo({"preset": "tps7h4003", "params": {}}, n=30)
    st = mc["stats"]["voutSet"]
    assert st["min"] < 1.0 < st["max"]
    assert sum(mc["pmHist"]["counts"]) == 30


# -- electrothermal: R_DS(on) follows T_J ---------------------------------------------------------------

def test_rds_line_and_tj_solve():
    from powerstage import topology as tp
    p = defaults("lm61460")
    assert tp.rds(p, "hs", 25) == pytest.approx(0.041)
    assert tp.rds(p, "hs", 150) == pytest.approx(0.082)
    assert tp.rds(p, "ls", None) == pytest.approx(0.045)  # no T_J: the hot maximum
    tj, loss = tp.solve_tj("buck", p, {}, 12, 400e3, 6, 25)
    assert tj == pytest.approx(25 + loss["pic"] * p["rthja"], abs=0.05)  # self-consistent
    assert 25 < tj < 150
    hot = dict(p, rthja=200)  # a board that cannot remove the heat runs away
    assert tp.solve_tj("buck", hot, {}, 12, 400e3, 6, 85)[0] == math.inf


def test_generic_model_is_workbook_plus_ridley_pole():
    """The generic current-mode model with the LM61460 internal network matches TI's workbook model except for
    Ridley's modulator-pole correction, which the workbook leaves out."""
    from powerstage.control import pcm
    p = defaults("lm61460")
    feat = {**preset("lm61460")["features"], "comp": "internal", "slope_internal": True}
    fsw = rt_to_fsw(feat, p["rt"])
    f = np.array([10.0, 100.0, 1e3, 3e4])
    a, _ = control.loop("pcm_internal", p, feat, 12, fsw, f)
    b, m = control.loop("pcm", p, feat, 12, fsw, f, "buck")
    diff = 20 * np.log10(abs(b) / abs(a))
    assert abs(diff[0]) < 0.3 and abs(diff[1]) < 0.3
    # at 30 kHz: the ratio of the two single-pole responses (the rest is the exact vs separated EA network)
    fp0 = 1 / (2 * math.pi * m["cout"] * m["Rload"])
    ridley = 20 * math.log10(abs(1 + 1j * 3e4 / fp0) / abs(1 + 1j * 3e4 / m["fp"]))
    assert diff[3] == pytest.approx(ridley, abs=0.3)


# -- boost: TPS55340 datasheet example (SLVSBD4 section 8.2.1) ---------------------------------------------

def test_tps55340_datasheet_example():
    from powerstage import topology as tp
    from powerstage.analysis import fsw_to_rt
    feat = preset("tps55340")["features"]
    res = analyze({"preset": "tps55340"})
    p = res["params"]
    fsw = rt_to_fsw(feat, p["rt"])
    assert fsw == pytest.approx(600e3, rel=0.01)  # RFREQ 78.7 kΩ for 600 kHz (Eq. 1)
    assert row(res, "R_{T} for target")["value"][0] == pytest.approx(79.0, abs=0.8)  # "78.4 kΩ"
    duty = row(res, "Duty cycle")["value"]  # V_IN max / nom / min
    assert duty[0] == pytest.approx(51.0, abs=0.1) and duty[2] == pytest.approx(79.6, abs=0.1)  # 51 % and 80 %
    assert row(res, "Inductor DC current")["value"] == pytest.approx(4.52, abs=0.01)
    at600 = analyze({"preset": "tps55340", "params": {"rt": fsw_to_rt(feat, 600e3)}})  # 78.7 kΩ gives 603 kHz
    assert row(at600, "L for ripple")["value"] == pytest.approx(7.53, abs=0.02)
    lo = tp.op_point("boost", p, feat, 5, fsw)
    assert lo["ripple"] == pytest.approx(0.663, abs=0.01)
    assert lo["irms"] == pytest.approx(4.52, abs=0.01) and lo["ipk"] == pytest.approx(4.85, abs=0.01)
    assert lo["cin_rms"] == pytest.approx(0.191, abs=0.003)
    assert row(res, "C for ripple")["value"] == pytest.approx(8.8, abs=0.1)
    assert row(res, "C for load step")["value"] == pytest.approx(11.05, abs=0.1)  # "11.1 µF"
    assert row(res, "Output RMS ripple current")["value"] == pytest.approx(1.58, abs=0.01)
    assert row(res, "Maximum output current")["value"] == pytest.approx(0.871, abs=0.005)
    assert row(res, "R_{FBB} calculated")["value"][0] == pytest.approx(10.09, abs=0.01)  # R1 = 185.3k for R2 = 10k
    for c in res["loop"]["cases"]:
        assert c["pm"] > 45


def test_tps55340_efficiency_matches_figure_8_3():
    from powerstage import topology as tp
    p, feat = defaults("tps55340"), preset("tps55340")["features"]
    fsw = rt_to_fsw(feat, p["rt"])
    for vin, io, ref in [(5, 0.4, 91.5), (5, 0.8, 87), (12, 0.4, 95.6), (12, 1.2, 95.7), (12, 2.0, 95.0)]:
        eff = tp.solve_tj("boost", p, feat, vin, fsw, io, 25)[1]["eff"] * 100
        assert eff == pytest.approx(ref, abs=1.0)


def test_tps7h4003_efficiency_matches_figures_6_18_and_6_25():
    from powerstage import topology as tp
    base = defaults("tps7h4003")
    for fsw, L, dcr, pts in [(100e3, 10, 6.8, [(2, 93), (10, 84), (18, 73)]),
                             (500e3, 1, 0.93, [(2, 86.5), (10, 80), (18, 71.5)])]:
        p = dict(base, vinNom=5, vinMin=5, vinMax=5, vout=1, L=L, Lder=L, dcr=dcr)
        for io, ref in pts:
            eff = tp.solve_tj("buck", p, {}, 5, fsw, io, 25)[1]["eff"] * 100
            assert eff == pytest.approx(ref, abs=2.5)


# -- inverting buck-boost ----------------------------------------------------------------------------------

def test_inverting_buck_boost():
    from powerstage import topology as tp
    res = analyze({"preset": "lm61460_ibb"})
    p, feat = res["params"], preset("lm61460_ibb")["features"]
    assert tp.duty("ibb", p, feat, 12) == pytest.approx(5 / 17)
    op = tp.op_point("ibb", p, feat, 8, 400e3)
    assert op["il"] == pytest.approx(3 + 5 * 3 / (0.88 * 8))  # I_L = I_OUT + I_IN
    assert all(c["status"] == "ok" for c in res["checks"]), [c for c in res["checks"] if c["status"] != "ok"]
    stress = next(c for c in res["checks"] if c["title"].startswith("IC voltage"))
    assert "21" in stress["detail"]  # V_IN max + |V_OUT| = 16 + 5
    # turn-on is referred to V_IN: the EN divider spans V_IN + |V_OUT|
    assert row(res, "Turn-on voltage")["value"] == pytest.approx(1.263 * (255 + 30.1) / 30.1 - 5, abs=1e-3)
    assert 6 < row(res, "Turn-on voltage")["value"] < 8  # starts below V_IN min 8 V


# -- parts library -----------------------------------------------------------------------------------------

def test_library_entries_carry_values_and_sources():
    from powerstage.library import load
    lib = load()
    assert len(lib["inductors"]) >= 60 and len(lib["capacitors"]) >= 400
    for p in lib["inductors"]:
        assert p["L"] > 0 and p["dcr"] > 0 and p["isat"] > 0 and p["source"]
    for c in lib["capacitors"]:
        assert c["C"] > 0 and c["V"] > 0 and c["source"]
    by_pn = {p["pn"]: p for p in lib["inductors"]}
    # the two inductors the TPS7H4003-SEP efficiency curves were measured with (Coilcraft tables)
    assert (by_pn["XAL1580-102ME_"]["L"], by_pn["XAL1580-102ME_"]["dcr"], by_pn["XAL1580-102ME_"]["isat"]) == (1.0, 0.93, 73.5)
    assert (by_pn["XAL1510-103ME_"]["L"], by_pn["XAL1510-103ME_"]["dcr"]) == (10.0, 6.8)
    kemet = {c["pn"]: c for c in lib["capacitors"]}
    assert (kemet["T520D337M006ATE010"]["esr"], kemet["T520D337M006ATE010"]["irms"]) == (10.0, 4.7)


# -- topology explorer (no IC) ------------------------------------------------------------------------------

@pytest.mark.parametrize("topo", ["buck", "boost", "ibb"])
def test_topology_explorer_without_an_ic(topo):
    res = analyze({"preset": f"explore_{topo}", "params": {"fsw": 650}})
    ids = [s["id"] for s in res["sections"]]
    assert "uvlo" not in ids and "slope" in ids  # no EN divider; slope compensation as k × m2
    assert not any(r.get("key") == "rt" for s in res["sections"] for r in s["rows"])  # f_SW is typed in
    assert res["loop"]["fsw"] == pytest.approx(650e3)
    assert not any(b[0] in ("RT", "RENT", "RENB") for b in res["bom"])
    assert res["schematic"]["rt"] is None and res["schematic"]["part"] == "Controller"
    assert all(c["status"] == "ok" for c in analyze({"preset": f"explore_{topo}"})["checks"])


def test_explorer_slope_compensation_sets_the_sampling_q():
    from powerstage.control import pcm
    from powerstage.presets import defaults
    p, feat = defaults("explore_buck"), preset("explore_buck")["features"]
    # k = 0.5 of the down-slope: m_c = 1 + 0.5 · m2/m1 = 1 + 0.5 · D/(1 − D) for a buck
    m = pcm.params(p, feat, "buck", 12, 500e3)
    d = m["D"]
    assert m["mc"] == pytest.approx(1 + 0.5 * d / (1 - d), rel=1e-6)
    no_slope = pcm.params({**p, "seK": 0}, feat, "buck", 12, 500e3)
    assert no_slope["mc"] == pytest.approx(1.0)


# -- TPS6284x: DCS-Control, fixed 1.8 MHz, VSET table (SLVSEC6D) --------------------------------------------

def test_tps62840_family():
    res = analyze({"preset": "tps62840"})
    assert res["loop"] is None and res["step"] is None and res["noLoop"]  # no small-signal model is invented
    assert res["scalars"]["fsw"] == pytest.approx(1800)
    on_time = row(res, "On-time")["value"]  # V_IN max / nom / min = 4.2 / 3.6 / 3.0 V
    assert on_time[1] == pytest.approx(1.8 / 3.6 * 556, abs=0.5)
    assert row(res, "R_{SET}")["value"] == 0  # 1.8 V: VSET to GND (Table 1)
    assert row(res, "Effective output capacitance")["status"] == "ok"  # 10 µF at −50 % = 5 µF, in 3–40 µF
    ids = [s["id"] for s in res["sections"]]
    assert "uvlo" not in ids and "loopm" not in ids and "comp" not in ids and "ff" not in ids
    assert [b[0] for b in res["bom"]] == ["CIN", "COUT", "L", "RSET"]
    # the other variants' tables
    r41 = analyze({"preset": "tps62841", "params": {"vout": 1.0}})
    assert row(r41, "R_{SET}")["value"] == pytest.approx(4.32)
    r42 = analyze({"preset": "tps62842", "params": {"vout": 3.49}})
    assert row(r42, "R_{SET}")["value"] == pytest.approx(102)
    # a voltage outside the table is flagged, with the nearest setting
    off = analyze({"preset": "tps62840", "params": {"vout": 2.05}})
    assert next(c for c in off["checks"] if c["title"] == "Output voltage available")["status"] == "bad"
    # L outside the stable window is flagged
    big_l = analyze({"preset": "tps62840", "params": {"L": 4.7, "Lder": 4.7}})
    assert next(c for c in big_l["checks"] if c["title"].startswith("L and C_{OUT}"))["status"] == "bad"


def test_tps62840_forced_pwm_efficiency_matches_figure_24():
    from powerstage import topology as tp
    p = defaults("tps62840")
    for vout, io, ref in [(1.8, 0.1, 91.5), (1.8, 0.3, 90), (1.8, 0.7, 82), (3.3, 0.1, 96.5), (3.3, 0.7, 88),
                          (1.2, 0.1, 89), (1.2, 0.7, 78), (0.8, 0.1, 86), (0.8, 0.7, 73)]:
        eff = tp.solve_tj("buck", dict(p, vout=vout), {}, 3.6, 1.8e6, io, 25)[1]["eff"] * 100
        assert eff == pytest.approx(ref, abs=1.5), (vout, io)


def test_fixed_frequency_buck_has_no_duty_rows_from_other_topologies():
    res = analyze({"preset": "tps62840"})
    freq = next(s for s in res["sections"] if s["id"] == "freq")
    assert [r["label"] for r in freq["rows"]] == ["Switching frequency (set by the IC)", "On-time"]


# -- invalid inputs are named, never a crash ---------------------------------------------------------------

def test_bad_inputs_name_the_field():
    from powerstage.analysis import InputError
    with pytest.raises(InputError) as e:
        analyze({"preset": "lm61460", "params": {"iout": 0}})
    assert e.value.key == "iout" and "above 0" in str(e.value)
    client = TestClient(create_app(web_dist=None))
    r = client.post("/api/analyze", json={"preset": "tps62840", "params": {"L": 0}})
    assert r.status_code == 422 and r.json()["detail"]["field"] in ("L", "Lder")


@pytest.mark.parametrize("pid", sorted(presets()))
def test_no_input_value_crashes_the_engine(pid):
    from powerstage.analysis import InputError
    keys = ["iout", "vout", "L", "Lder", "vinMin", "vinMax", "fsw", "coCer", "rt", "r3", "c1", "rfbb", "kind",
            "etaEst", "esr", "dcr", "cin", "cff", "css", "rsc", "fco", "seK", "coCerDer", "rthja", "tsw"]
    for k in keys:
        for v in (0, 1e-4, -1, 1e4):
            try:
                json.dumps(analyze({"preset": pid, "params": {k: v}}), allow_nan=False)
            except InputError:
                pass


def test_browser_engine_matches_the_server():
    """The browser runs service.call_json on the same package: same results, same 422s, as the HTTP API."""
    from powerstage import service

    client = TestClient(create_app(web_dist=None))
    cases = [
        ("analyze", "/api/analyze", {"preset": "tps55340", "params": {"fsw": 700}}),
        ("analyze", "/api/analyze", {"preset": "lm61460", "params": {"vout": -3}}),
        ("analyze", "/api/analyze", {"preset": "no_such_part", "params": {}}),
        ("sweep", "/api/sweep",
         {"design": {"preset": "explore_buck", "params": {}}, "key": "fsw", "start": 200, "stop": 1000, "n": 7}),
        ("montecarlo", "/api/montecarlo", {"design": {"preset": "tps7h4003", "params": {}}, "n": 20, "seed": 3}),
    ]
    for op, path, body in cases:
        local = json.loads(service.call_json(op, json.dumps(body)))
        res = client.post(path, json=body)
        assert local["status"] == res.status_code, (op, body)
        assert local["body"] == res.json(), (op, body)


def test_engine_bundle_holds_the_engine_only():
    import io
    import zipfile

    client = TestClient(create_app(web_dist=None))
    info = client.get("/api/engine").json()
    res = client.get(info["bundle"].removeprefix("api/").join(["/api/", ""]))
    assert res.status_code == 200 and "immutable" in res.headers["cache-control"]
    names = zipfile.ZipFile(io.BytesIO(res.content)).namelist()
    assert "powerstage/service.py" in names and "powerstage/presets/lm61460.json" in names
    # nothing that needs FastAPI or a terminal
    assert not any(n.startswith("powerstage/server/") or n.endswith(("cli.py", "launcher.py")) for n in names)
    assert client.get("/api/engine.zip", headers={"If-None-Match": res.headers["etag"]}).status_code == 304
