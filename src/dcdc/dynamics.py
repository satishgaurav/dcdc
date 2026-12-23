"""Frequency- and time-domain results from a loop model: Bode data, margins, output impedance, load step."""
from __future__ import annotations

import math

import numpy as np

TAU = 2 * math.pi


def log_grid(f0: float = 10, f1: float = 1e7, per_decade: int = 40) -> np.ndarray:
    n = round(math.log10(f1 / f0) * per_decade)
    return f0 * 10 ** (np.arange(n + 1) / per_decade)


def bode(t: np.ndarray, f: np.ndarray) -> dict:
    """Gain (dB), phase (deg, error-amp inversion as +180°), crossover, phase and gain margin."""
    gain = 20 * np.log10(np.abs(t))
    phase = np.degrees(np.unwrap(np.angle(t))) + 180
    fc = pm = gm = math.nan
    ic = -1
    for i in range(1, len(f)):
        if gain[i - 1] > 0 >= gain[i]:
            k = gain[i - 1] / (gain[i - 1] - gain[i])
            fc = 10 ** (math.log10(f[i - 1]) + k * math.log10(f[i] / f[i - 1]))
            pm = float(phase[i - 1] + k * (phase[i] - phase[i - 1]))
            ic = i
            break
    if ic > 0:
        for i in range(ic, len(f)):
            if phase[i - 1] > 0 >= phase[i]:
                k = phase[i - 1] / (phase[i - 1] - phase[i])
                gm = -float(gain[i - 1] + k * (gain[i] - gain[i - 1]))
                break
    return {"f": f, "gain": gain, "phase": phase, "fc": fc, "pm": pm, "gm": gm}


def zout_open(p: dict, f: np.ndarray) -> np.ndarray:
    """Open-loop output impedance of a current-mode stage: the load in parallel with the output capacitor banks
    (the modulator behaves as a current source)."""
    s = 1j * TAU * f
    ccer = p["coCer"] * (1 - p["coCerDer"] / 100) * 1e-6
    cel = p["coEl"] * (1 - p["coElDer"] / 100) * 1e-6
    y = np.full(f.shape, p["iout"] / p["vout"], dtype=complex)
    if ccer > 0:
        y = y + s * ccer
    if cel > 0:
        y = y + 1 / (p["esr"] * 1e-3 + 1 / (s * cel))
    return 1 / y


def load_step(p: dict, tfun, fsw: float, fc: float, di: float) -> dict:
    """V_OUT deviation for a load-current step of di amps, from the closed-loop output impedance (linear model:
    no current-limit or inductor slew limits). tfun(f) returns the loop gain and its model."""
    span = 15 / fc if math.isfinite(fc) and fc > 0 else 2e-3
    n = 8192
    df = 1 / span
    while (n // 2) * df < 4 * fsw and n < 1 << 17:
        n *= 2
    f = np.arange(n // 2 + 1) * df
    f[0] = df * 1e-3
    t_loop, _ = tfun(f)
    zcl = zout_open(p, f) / (1 + t_loop)
    h = np.fft.irfft(zcl, n=n) * n * df  # impulse response of Zcl
    dt = 1 / (n * df)
    step = np.cumsum(h) * dt
    t = np.arange(n) * dt
    keep = t <= span * 0.8
    t, step = t[keep], step[keep]
    v = -di * step
    pre = max(1, len(t) // 8)
    tt = np.concatenate([np.linspace(-t[pre], 0, pre, endpoint=False), t])
    vv = np.concatenate([np.zeros(pre), v])
    i_peak = int(np.argmax(np.abs(v)))
    final = v[-1]
    band = 0.01 * p["vout"]
    out = np.nonzero(np.abs(v - final) > band)[0]
    settle = float(t[out[-1]]) if len(out) else 0.0
    idx = np.linspace(0, len(tt) - 1, min(len(tt), 600)).astype(int)
    return {"t": tt[idx] * 1e6, "v": vv[idx] * 1e3, "peak": float(v[i_peak]), "t_peak": float(t[i_peak]),
            "settle": settle, "di": di}


def zout_curves(p: dict, f: np.ndarray, t_loop: np.ndarray) -> dict:
    zo = zout_open(p, f)
    return {"open": np.abs(zo), "closed": np.abs(zo / (1 + t_loop))}
