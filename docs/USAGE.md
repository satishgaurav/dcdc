# Using dcdc

This guide walks through installing dcdc, designing a converter in the browser, checking a design from the
command line, and adding your own parts and devices. See the [README](../README.md) for the engine's internals,
validation and limits.

**Just want to try it?** Open the hosted version at https://satishgaurav.com/dcdc/. It's the same
app with nothing to install. Install it locally (below) to use the CLI, add your own parts or work offline.

## 1. Install

You need [uv](https://docs.astral.sh/uv/) (Python 3.11+; uv installs it). To rebuild the web UI you also need Node.js and the
Vite+ CLI (`vp`).

```
git clone https://github.com/satishgaurav/dcdc.git
cd dcdc
uv sync                                    # Python engine and server into .venv
cd web && vp install && vp build && cd ..  # build the web UI (once, and after UI changes)
```

## 2. Start the app

```
uv run dcdc
```

This starts the server on `http://127.0.0.1:8766` in the background (or reuses one already running there) and
opens the app in your browser. Options:

| Option | Effect |
|---|---|
| `--port 9000` | Use another port |
| `--host 0.0.0.0` | Listen on every interface (to reach it from another machine) |
| `--no-browser` | Print the link instead of opening it |

To open a specific device directly, add `?preset=<id>` to the URL, e.g.
`http://127.0.0.1:8766/?preset=tps55340`. These links can be shared with anyone who can reach the server.

## 3. Design a converter in the browser

### Pick a starting point

Use the **Device** menu in the header:

* **Explore a topology (no IC)**: buck, boost or inverting buck-boost with neutral switch, controller and
  thermal values. Use this when you haven't chosen a part yet. You enter the switching frequency directly.
* **Devices**: a specific regulator (LM61460, TPS7H4003-SEP, TPS55340, TPS6284x, …). It loads the datasheet's
  example design, the part's limits and its control model.

### Work down the design steps

The left column holds the design steps in order. For a buck, these are: *Supply and load → Switching frequency →
Output inductor → Output capacitor → Feedforward/compensation → Input capacitor → UVLO divider → Output voltage
divider → Losses and junction temperature*. The *Device constants*, *Loop model parameters* and *Loss model*
steps at the bottom are folded. Open them to override a datasheet value.

On a phone or tablet the page shows one column at a time: switch between **Inputs** and **Results** under the
header. The key figures stay in view while you edit.

* **Inputs** are editable fields. Everything recalculates as you type.
* **Calculated rows** show the value the engine derived. With **Formulas** on (header button), each row also
  shows the equation used, so you can check it against the datasheet.
* An invalid input (e.g. a negative value or a text typo) is highlighted and named in a red banner. The app keeps
  showing the last result that worked until you fix the input. **Reset this design** in the banner returns to the
  preset's example.
* **Pick parts from the library.** The *Output inductor* and *Output capacitor* steps contain pickers listing
  real Coilcraft inductors and KEMET / ceramic capacitors, filtered to what the design needs. Choosing one fills in
  L, DCR, C, ESR and derating for you.

Your edits are kept per device in the browser's local storage, so a reload or switching devices doesn't lose
them.

### Read the results

The header shows key figures (output, f<sub>SW</sub>, L/C<sub>OUT</sub>, crossover, phase margin, load-step
deviation, efficiency, T<sub>J</sub>), colour-coded green, amber and red, led by the number of checks passed:
click it to jump to the design checks. On the right, from top to bottom:

| Panel | What it tells you |
|---|---|
| **Design checks** | Every pass/warn/fail rule with the numbers behind it. Start here. |
| **Loop stability** | Bode plot of loop gain and phase at V<sub>IN</sub> min/nom/max, crossover, phase and gain margin, RHP zero (boost/IBB) |
| **Load step** | Simulated output deviation for the load step in *Supply and load*, plus closed-loop output impedance |
| **Switching waveforms** | Inductor, switch and capacitor currents over a cycle |
| **Losses and efficiency** | Loss breakdown (conduction, switching, gate, quiescent, inductor DCR) and efficiency vs load |
| **Thermal** | Junction temperature with R<sub>DS(on)</sub> following T<sub>J</sub>, and maximum ambient vs load (derating) |
| **Constant-frequency window** | Where minimum on/off time forces the part out of fixed frequency across V<sub>IN</sub> |
| **What-if sweep** | Sweep one input across a range and plot how results move |
| **Tolerance analysis** | Monte Carlo over the preset's component tolerances: distribution of the worst-case phase margin and other results |
| **Schematic** | The circuit with the current component values |
| **Bill of materials** | Every part with its value and the library part number, if you picked one |

### Compare, save and share

| Header button | Use |
|---|---|
| **Snapshot** | Freezes the current result. Charts then show it as a dashed overlay, so you can change something and see the before/after. **Clear** removes it. |
| **BOM** | Copies the bill of materials to the clipboard as tab-separated text (pastes into a spreadsheet) |
| **Save** | Downloads the design as `<preset>-design.json` |
| **Open** | Loads a saved design file |
| **Reset** | Returns to the preset's example design |
| Theme icon | Switches between light (the default) and dark |

## 4. Check designs from the command line

`dcdc-cli` runs the same engine without the browser. It prints the key results, every check and the BOM.

```
uv run dcdc-cli --preset lm61460                         # the preset's example design
uv run dcdc-cli my-design.json                           # a design saved from the web app
uv run dcdc-cli my-design.json --set fsw=600 --set rt=133   # override inputs
uv run dcdc-cli --preset tps55340 --json > result.json   # the full result as JSON
```

The exit code is `1` if any check fails and `0` otherwise, so the CLI can gate a design file in CI:

```
uv run dcdc-cli hardware/buck-5v.json || echo "design no longer passes"
```

`--set` keys are the input names shown in the design file (`vinMin`, `vinMax`, `vout`, `iout`, `fsw`, `L`,
`coCer`, `esr`, `rthja`, …). Run `uv run dcdc-cli --help` for the list of presets.

### Design file format

```json
{
  "preset": "lm61460",
  "params": { "vinMax": 24, "vout": 3.3, "iout": 4, "L": 3.3 }
}
```

`params` holds only what you changed. Everything else comes from the preset's defaults.

## 5. Add your own parts

To add parts to the pickers, create a folder with `inductors.json` and/or `capacitors.json` and point the server
at it:

```
DCDC_LIBRARY_DIR=~/my-parts uv run dcdc-web
```

Each file is a JSON list. Your parts are listed after the built-in ones. Use the same fields as the built-in
library (`src/dcdc/library/`):

```json
[
  { "mfr": "Acme", "pn": "ACM1040-472", "series": "ACM1040", "L": 4.7, "dcr": 0.012, "dcrMax": 0.014,
    "isat": 12.0, "isatDef": "30 % drop", "irms20": 9.0, "irms40": 12.5, "source": "Acme datasheet rev B" }
]
```

```json
[
  { "mfr": "Acme", "pn": "X7R 1210 22 µF 25 V", "type": "ceramic", "C": 22, "V": 25, "esr": 0.003,
    "bias": [[5, 15.0], [12, 9.0]], "irms": null, "case": "1210", "source": "Acme DC-bias curve" }
]
```

Units are µH, Ω, A, µF and V. For a ceramic, `bias` lists `[volts, effective µF]` points.

## 6. Add a device

A device is one JSON file in `src/dcdc/presets/` with these keys: `id`, `name`, `vendor`, `title`,
`topology` (`buck`, `boost` or `ibb`), `control`, `source`, `notes`, `features`, `field_overrides`, `device`
(datasheet constants), `defaults` (the example design) and `tolerances` (for Monte Carlo).

1. Copy the closest existing preset (same topology and control scheme).
2. Replace the device constants and example design with values from the new datasheet. Cite the section in
   `source`.
3. Add a test in `tests/test_engine.py` that pins the results to the datasheet's worked example.
4. Run `uv run pytest tests`.

A part whose control scheme the engine doesn't model yet needs a new model in `control/`.

## 7. Host it for a team

```
cd web && vp build && cd ..
uv run dcdc-web --host 0.0.0.0 --port 8080
```

One process serves the API and the built UI. Environment variables:

| Variable | Effect |
|---|---|
| `DCDC_WEB_DIST` | Serve the UI from another build folder |
| `DCDC_BASE=/tools/dcdc/` | Set at `vp build` time to serve the UI under a sub-path |
| `DCDC_LIBRARY_DIR` | Add your own parts (see above) |

**Where calculations run.** The page answers its first design from the server. Meanwhile it loads the same
Python engine into the browser: [Pyodide](https://pyodide.org) and numpy from the jsDelivr CDN (about 9 MB, cached
after the first visit), plus the engine package from `GET /api/engine.zip`. From then on, edits, sweeps and Monte
Carlo runs are calculated locally with no network round trip. The page footer says which one is in use. Add
`?engine=server` to the URL to keep everything on the server, e.g. to compare results or when the CDN is blocked.

The JSON API is also usable directly: `GET /api/presets`, `GET /api/library`, `POST /api/analyze` (body: a design
file), `POST /api/sweep`, `POST /api/montecarlo`. Interactive API docs are at `/docs`.

## 8. Before you build hardware

dcdc is a design aid, not a sign-off tool. Loop models are first-order approximations of the datasheet
models, it covers CCM only, and losses and thermal results are estimates. Replace R<sub>θJA</sub> with your board's
value. See [Limits](../README.md#limits) and verify every design on the bench.
