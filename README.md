<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.png">
    <img alt="dcdc: switching-converter designer" src="docs/images/logo-light.png" width="380">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/satishgaurav/dcdc/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/satishgaurav/dcdc/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab.svg">
  <a href="https://satishgaurav.com/dcdc/"><img alt="Live demo" src="https://img.shields.io/badge/demo-satishgaurav.com%2Fdcdc-c41230.svg"></a>
</p>

<p align="center">
  <b>Design a DC-DC converter and see every number's formula, check and consequence, live.</b><br>
  Buck, boost and inverting buck-boost · component sizing · loop stability · load step · losses and thermal
</p>

<p align="center">
  <a href="https://satishgaurav.com/dcdc/"><b>Try it in your browser</b></a> (nothing to install) ·
  <a href="docs/USAGE.md">Usage guide</a> ·
  <a href="#quick-start">Run it locally</a>
</p>

<p align="center">
  <img alt="dcdc designing an LM61460 buck: inputs on the left, design checks and loop stability on the right" src="docs/images/screenshot.png" width="860">
</p>

## Why dcdc exists

Designing a switching regulator means working through a chain of datasheet equations: switching frequency, then the
inductor, then output capacitance, compensation, the input capacitor, dividers, losses and junction temperature.
Each step feeds the next, and each has to hold at minimum, nominal and maximum input voltage. In practice that work
is spread across a datasheet PDF, a vendor spreadsheet that covers one part and hides its formulas in cells, a
closed online tool, and a circuit simulator that only helps once a schematic exists.

dcdc puts the whole chain in one place and keeps it live. Change one input and every downstream value, check,
Bode plot, load-step response and thermal curve updates at once. Every calculated value shows the formula that
produced it, so the result can be checked by hand, taught from, or argued with. The models are open, and the tests
pin them to the datasheet and TI workbook numbers they came from.

## Why it matters

Power-supply mistakes tend to surface late and expensively: a loop with too little phase margin that rings or
oscillates on the bench, an inductor that saturates at maximum load, output capacitance that disappears under DC
bias, or a junction that runs away at maximum ambient. Usually the board has to be spun again. Most of these are
visible in the equations long before layout, if someone works through them at every corner. dcdc does that every
time an input changes, and shows which check fails and why.

It is also built to stay useful after the first design:

- **Transparent:** the formula behind every value, with the source of every device constant and library part.
- **Validated:** `tests/test_engine.py` pins loop gain, efficiency and the datasheet worked examples (see
  [Validation](#validation)).
- **Repeatable:** a design is a small JSON file. The same engine runs headless (`dcdc-cli`), so a saved design can
  be re-checked in CI when the engine or the design changes.
- **Portable:** the engine runs in the browser (Pyodide), so the hosted app works with no install; it runs
  locally too, where the local server does the calculations.

## Features

- **Design steps** in order (supply, switching frequency, inductor, output and input capacitors, compensation, UVLO
  and feedback dividers, losses and junction temperature), each row with its formula and a status.
- **Design checks** across V<sub>IN</sub> min / nom / max, colour-coded, with the key figures always in view.
- **Loop stability:** Bode gain and phase, crossover, phase and gain margin, right-half-plane zero (boost / IBB),
  and the model's equations, poles and zeros.
- **Load step** from the closed-loop output impedance, plus switching waveforms.
- **Losses and thermal:** loss breakdown, efficiency vs. load, R<sub>DS(on)</sub> following T<sub>J</sub>, thermal
  derating and a junction-temperature map.
- **Parts library:** real inductors and capacitors (Coilcraft XAL, KEMET T520 and ceramics with DC-bias data),
  filtered by what the design needs.
- **Studies:** what-if sweeps over any input, and Monte Carlo over the part tolerances.
- **Schematic and BOM** with the current values, a snapshot to compare against, and save / open as JSON.
- **Device presets** for TI parts, and *Explore a topology* presets for when no IC is chosen yet.

<p align="center">
  <img alt="dcdc on a phone: the loop stability results" src="docs/images/screenshot-phone.png" width="260">
</p>

## Quick start

Needs [uv](https://docs.astral.sh/uv/) and, to build the web UI, Node with pnpm.

```
git clone https://github.com/satishgaurav/dcdc.git
cd dcdc
uv sync                                    # install deps into .venv
cd web && vp install && vp build && cd ..  # build the UI once (and after UI changes)
uv run dcdc                                # start the server if needed and open the app in the browser
uv run dcdc-cli --preset tps7h4003         # headless: checks, key results and BOM
uv run dcdc-cli design.json --set fsw=600 --set rt=133
uv run pytest                              # engine tests
```

Open a device directly with `http://127.0.0.1:8766/?preset=tps7h4003`. The [usage guide](docs/USAGE.md) covers
the browser workflow, the CLI, adding parts and devices, and hosting.

Development (two terminals):

```
uv run dcdc-web --reload                   # API on http://127.0.0.1:8766
cd web && vp install && vp dev             # UI with hot reload; /api is proxied to the server
```

Checks: `cd web && vp check && vp test` (format, lint, type-check, unit tests) and `uv run pytest`. CI runs both
on every push and pull request.

Production: `cd web && vp build`, then `uv run dcdc-web --host 0.0.0.0 --port 8080` serves the API and the
built UI from one process (`DCDC_WEB_DIST` points at another build folder; `DCDC_BASE=/sub/path/` at
build time serves the UI under a sub-path). Or as a container (two-stage `Dockerfile`: Node builds the UI, a slim
Python image runs the server):

```
docker build -t dcdc .
docker run -p 8080:8080 dcdc
```

Hosted at https://satishgaurav.com/dcdc: `deploy/cloudflare` is a Cloudflare Worker that forwards that
path to this container for the API (`cd deploy/cloudflare && npm ci && npx wrangler deploy`, with Docker
running and pnpm installed). The UI is built into Workers Static Assets by the same command, so the page and its
files deploy together; in the browser, the engine then runs locally (Pyodide).

## Presets

**No IC yet?** Pick *Explore a topology* in the device menu (`explore_buck`, `explore_boost`, `explore_ibb`, or
`?preset=explore_boost`). These presets have no part behind them: you type the switching frequency directly, there is
no RT, EN/UVLO or soft-start step, slope compensation is k × the inductor down-slope, and the switch, controller and
thermal values are neutral assumptions you edit like any other input. Sizing, loop, load step, losses, schematic,
parts library, sweep and Monte Carlo all work the same.

| Preset | Part | Control | Source |
|---|---|---|---|
| `lm61460` | LM61460(-Q1), 3–36 V in, 6 A | Peak current mode, internal compensation (tune with C<sub>OUT</sub> and C<sub>FF</sub>) | TI LM61460 Design Tool workbook; datasheet Fig. 32/33 for the loss model |
| `tps7h4003` | TPS7H4003-SEP, 3–7 V in, 18 A | Peak current mode, external Type 2 compensation (R3, C1, C2) and R<sub>SC</sub> slope compensation | Datasheet SLVSG41 (Jan 2022), sections 6.5, 7.3 and 8.2 |
| `tps55340` | TPS55340, 2.9–32 V in, 40 V / 5 A switch, **boost** | Peak current mode, Schottky rectifier, external Type 2 compensation | Datasheet SLVSBD4, sections 6.5, 7.3 and 8.2.1 |
| `lm61460_ibb` | LM61460 as an **inverting buck-boost** (−5 V) | LM61460's internal compensation on a current-mode IBB power stage | LM61460 datasheet and workbook constants; example design by dcdc, not a TI reference |
| `tps62840`, `tps62841`, `tps62842` | TPS6284x, 1.8–6.5 V in, 750 mA, 60 nA I<sub>Q</sub> (0.8–1.55 V / 1.8–3.3 V / 1.8–3.6 V output sets) | DCS-Control, internally compensated, fixed 1.8 MHz; V<sub>OUT</sub> picked by R<sub>SET</sub> on VSET. No loop model is published, so stability is checked against the datasheet's effective L (1.51–2.9 µH) and C<sub>OUT</sub> (3–40 µF) ranges | Datasheet SLVSEC6D (7.3, 7.5, Table 1, 8.3, 8.4, 9.2); losses fitted to Figure 24 |

A preset is one JSON file in `src/dcdc/presets/`: the topology, the control scheme, the device constants,
the features that differ between parts (RT equation, UVLO model, soft-start, output-capacitor rules), an example
design, and the tolerances for Monte Carlo. Adding a part that uses an existing control scheme means adding its
JSON and a test pinned to its datasheet example.

## How the engine is organised

* `analysis.py`: steady state, component sizing, checks, losses and the chart data for one design. Every
  calculated row carries its formula (``V_{OUT}`` / ``x^{2}`` markup, rendered by the UI).
* `topology.py`: duty cycle, inductor / switch / capacitor currents, ripple, switch stress and losses for buck,
  boost and inverting buck-boost, and the electrothermal solve: R<sub>DS(on)</sub> runs on a line from the 25 °C
  typical to the hot maximum, and T<sub>J</sub> = T<sub>A</sub> + P<sub>IC</sub>(T<sub>J</sub>)·R<sub>θJA</sub> is iterated
  (runaway is reported).
* `control/`: `pcm_internal` is ported from the LM61460 workbook's Case sheets (kept for fidelity to TI's tool);
  `pcm` is a current-mode model for all three topologies (modulator pole, ESR zero, right-half-plane zero, sampling
  double pole when the preset gives a slope-compensation value) with an exact g<sub>m</sub>-amplifier network, internal
  or external. On the LM61460 it differs from the workbook only by Ridley's modulator-pole correction (+2 dB above
  3 kHz), which the workbook leaves out.
* `library.py` + `library/`: 64 Coilcraft XAL inductors (L, DCR, I<sub>sat</sub>, I<sub>rms</sub>, from Coilcraft's
  tables), 419 KEMET T520 polymer capacitors (C, V, ESR, ripple current) and a few ceramics with DC-bias data from TI
  examples. Every entry names its source. Set `DCDC_LIBRARY_DIR` to a folder with your own `inductors.json` /
  `capacitors.json` to add parts. The UI's pickers filter by the design's needs and fill in the values.
* `dynamics.py`: Bode data and margins, closed-loop output impedance, and the load step (inverse FFT of
  Z<sub>OUT,closed</sub>).
* `studies.py`: parameter sweeps and Monte Carlo.

## Validation

`tests/test_engine.py` pins the engine to its sources:

* LM61460 loop gain and phase at 1 Hz to 1 MHz, V<sub>IN</sub> 8 V and 16 V, match the workbook to 0.01 dB / 0.02°.
* LM61460 calculator values (RT, L, C01/C03, UVLO and feedback resistors) match the workbook.
* LM61460 maximum ambient matches eight points read off datasheet Fig. 32 and 33 within 4 °C.
* TPS7H4003-SEP efficiency matches the 25 °C curves (Figures 6-18, 6-25; 100 and 500 kHz) within 2.5 points with
  the fitted loss terms; TPS55340 matches Figure 8-3 (5 V and 12 V in) within 1 point.
* TPS55340 reproduces the boost example: 600 kHz from 78.7 kΩ, D 51 % / 80 %, I<sub>IN</sub> 4.52 A, L<sub>min</sub>
  7.53 µH, ΔI<sub>L</sub> 663 mA, I<sub>L,rms</sub> 4.52 A, I<sub>L,pk</sub> 4.85 A, C<sub>OUT</sub> 8.8 µF (ripple) and 11.1 µF
  (transient), I<sub>CO,rms</sub> 1.58 A, I<sub>CIN,rms</sub> 191 mA, I<sub>OUT,max</sub> 0.871 A.
* The generic current-mode model equals the workbook model on the LM61460 below 1 kHz and differs above by exactly
  the Ridley pole term. The inverting buck-boost example passes every check.
* TPS7H4003-SEP reproduces the datasheet example: RT, L (0.9 µH), ripple, C<sub>OUT</sub> for transient (720 µF)
  and ripple, R<sub>BOTTOM</sub> (15.32 kΩ), R3 (8.66 kΩ at 30 kHz), C1 (≈12 nF), input ripple (11.4 mV),
  soft-start (≈2 ms) and the UVLO divider.

## Limits

* CCM only; light-load DCM/PFM operation is not modelled (the CCM boundary is shown). For the TPS6284x this means the
  results describe forced-PWM operation, not the 60 nA power-save region.
* Parts with internal hysteretic / DCS-type control (TPS6284x) have no published small-signal model, so the tool
  shows no Bode plot or simulated load step for them; it checks the datasheet's L and C<sub>OUT</sub> window instead.
* The load step is a linear small-signal result: it ignores current limit and the inductor slew limit.
* Loss and thermal results are estimates. The switching-loss time t<sub>sw</sub> is an effective, fitted value that
  also absorbs dead time, body-diode recovery and core loss. R<sub>θJA</sub> is the preset's value (TPS7H4003-SEP: the
  8 °C/W its EVM curves imply; the others: JEDEC) and should be replaced by your board's.
* TPS55340: the datasheet's slope-compensation equation is not legible in the PDF, so its sampling double pole is not
  modelled; with TI's R3/C4 the model crosses near 11 kHz where TI measured 6 kHz (model power-stage gain 31 dB vs
  24.8 dB measured at 6 kHz).
* The inductor picker's "L after derating" is an estimate from each part's 30 %-drop saturation point.

## License

dcdc is licensed under the [Apache License 2.0](LICENSE).

Device constants, curves and example designs come from the manufacturers' public datasheets and design tools; each
preset and library entry names its source. dcdc is a design aid, not a sign-off tool: verify every design on
hardware.
