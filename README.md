# PowerStage

*Switching-converter designer*

**[Try it in your browser](https://satishgaurav.com/tool/powerstage/)**. Nothing to install.

Live design calculator for switching converters (buck, boost and inverting buck-boost): component sizing with the
formula behind every value, loop stability (Bode, crossover, phase and gain margin, RHP zero), closed-loop output
impedance and load-step response, switching waveforms, losses with R_DS(on) following the junction temperature,
efficiency, thermal derating, a schematic, a parts library of real inductors and capacitors, a what-if sweep and
Monte Carlo tolerance analysis. Each device is a preset; the engine is shared.

The app runs in the browser (React, TypeScript, Tailwind, ECharts; toolchain: Vite+) on a local or hosted FastAPI
server that runs the Python engine. There is also a CLI.

**New here? Read the [usage guide](docs/USAGE.md)**. It covers installation, the browser workflow, the CLI, adding
parts and devices, and hosting.

```
uv sync                                    # install deps into .venv
cd web && vp install && vp build && cd ..  # build the UI once (and after UI changes)
uv run powerstage                          # start the server if needed and open the app in the browser
uv run powerstage-cli --preset tps7h4003   # headless: checks, key results and BOM
uv run powerstage-cli design.json --set fsw=600 --set rt=133
uv run pytest tests                        # engine tests
```

Open a device directly with `http://127.0.0.1:8766/?preset=tps7h4003`.

Development (two terminals):

```
uv run powerstage-web --reload          # API on http://127.0.0.1:8766
cd web && vp install && vp dev          # UI with hot reload; /api is proxied to the server
```

Checks: `cd web && vp check && vp test` (format, lint, type-check, unit tests) and `uv run pytest`.

Production: `cd web && vp build`, then `uv run powerstage-web --host 0.0.0.0 --port 8080` serves the API and the
built UI from one process (`POWERSTAGE_WEB_DIST` points at another build folder; `POWERSTAGE_BASE=/sub/path/` at
build time serves the UI under a sub-path). Or as a container (two-stage `Dockerfile`: Node builds the UI, a slim
Python image runs the server):

```
docker build -t powerstage .
docker run -p 8080:8080 powerstage
```

Hosted at https://satishgaurav.com/tool/powerstage: `deploy/cloudflare` is a Cloudflare Worker that forwards that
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
| `lm61460_ibb` | LM61460 as an **inverting buck-boost** (−5 V) | LM61460's internal compensation on a current-mode IBB power stage | LM61460 datasheet and workbook constants; example design by PowerStage, not a TI reference |
| `tps62840`, `tps62841`, `tps62842` | TPS6284x, 1.8–6.5 V in, 750 mA, 60 nA I<sub>Q</sub> (0.8–1.55 V / 1.8–3.3 V / 1.8–3.6 V output sets) | DCS-Control, internally compensated, fixed 1.8 MHz; V<sub>OUT</sub> picked by R<sub>SET</sub> on VSET. No loop model is published, so stability is checked against the datasheet's effective L (1.51–2.9 µH) and C<sub>OUT</sub> (3–40 µF) ranges | Datasheet SLVSEC6D (7.3, 7.5, Table 1, 8.3, 8.4, 9.2); losses fitted to Figure 24 |

A preset is one JSON file in `src/powerstage/presets/`: the topology, the control scheme, the device constants,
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
  examples. Every entry names its source. Set `POWERSTAGE_LIBRARY_DIR` to a folder with your own `inductors.json` /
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
