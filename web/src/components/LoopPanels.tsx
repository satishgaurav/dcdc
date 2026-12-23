import { Tx } from "../format";
import { CASE_LABEL, fHz, fmt } from "../text";
import { useSnapshot, useView } from "../store";
import type { Analysis, CaseKey } from "../types";
import { Chart, Legend } from "./Chart";
import { base, logLabel, type Palette } from "./chartkit";
import { ChartLabel, Panel, Pill } from "./Panel";

const CASES: CaseKey[] = ["min", "nom", "max"];
const pmStatus = (pm: number | null) =>
  pm == null ? "bad" : pm >= 45 ? "ok" : pm >= 30 ? "warn" : "bad";

function freqAxis(axis: ReturnType<typeof base>["axis"], name = "frequency (Hz)") {
  return {
    ...axis,
    type: "log",
    min: 10,
    max: 1e7,
    name,
    nameGap: 26,
    axisLabel: { ...axis.axisLabel, formatter: logLabel },
  };
}

const fTip = (f: number) => fHz(f, 1);

export function LoopPanel({ r }: { r: Analysis }) {
  const snap = useSnapshot((s) => s.snap);
  const formulas = useView((s) => s.formulas);
  const L = r.loop!; // rendered only for parts with a loop model
  const snapNom = snap?.result.loop?.cases.find((c) => c.k === "nom");
  const legend = [
    ...CASES.map((k, i) => ({ label: CASE_LABEL[k], color: `var(--s${i + 1})` })),
    ...(snap ? [{ label: `${snap.label} (VIN nom)`, color: "var(--faint)", dash: true }] : []),
  ];

  const series = (c: Palette, key: "gain" | "phase") => [
    ...L.cases.map((cs, i) => ({
      name: CASE_LABEL[cs.k],
      type: "line",
      showSymbol: false,
      data: L.f.map((f, j) => [f, cs[key][j]]),
      lineStyle: { width: 2, color: c.series[i] },
      itemStyle: { color: c.series[i] },
      markPoint:
        key === "gain" && cs.fc
          ? {
              symbol: "circle",
              symbolSize: 7,
              label: { show: false },
              data: [{ coord: [cs.fc, 0] }],
              itemStyle: { color: c.series[i] },
            }
          : key === "phase" && cs.fc && cs.pm != null
            ? {
                symbol: "circle",
                symbolSize: 7,
                label: { show: false },
                data: [{ coord: [cs.fc, cs.pm] }],
                itemStyle: { color: c.series[i] },
              }
            : undefined,
    })),
    ...(snap && snapNom
      ? [
          {
            name: `${snap.label}`,
            type: "line",
            showSymbol: false,
            data: L.f.map((f, j) => [f, snapNom[key][j]]),
            lineStyle: { width: 1.5, color: c.faint, type: "dashed" },
            itemStyle: { color: c.faint },
          },
        ]
      : []),
    {
      name: "_marks",
      type: "line",
      data: [],
      markLine: {
        symbol: "none",
        silent: true,
        lineStyle: { color: c.faint, type: "dashed", width: 1 },
        label: { color: c.muted, fontSize: 10, position: "insideEndTop" },
        data: [
          { xAxis: L.fsw / 2, label: { formatter: "fsw/2" } },
          { xAxis: L.fsw / 5, label: { formatter: "fsw/5" } },
          ...(L.frhp ? [{ xAxis: L.frhp, label: { formatter: "RHP zero (VIN min)" } }] : []),
          ...(key === "gain"
            ? [{ yAxis: 0, label: { formatter: "0 dB", position: "insideStartTop" } }]
            : [{ yAxis: 45, label: { formatter: "45°", position: "insideStartTop" } }]),
        ],
      },
    },
  ];

  return (
    <Panel
      id="loop"
      title="Loop stability"
      sub="Open-loop gain and phase at minimum, nominal and maximum input voltage. Dots mark the crossover; phase margin is the phase there."
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] border-collapse text-[13px]">
          <thead>
            <tr className="text-[11px] uppercase tracking-wider text-muted">
              {["Case", "Duty", "Crossover", "fc / fsw", "Phase margin", "Gain margin", "Mode"].map(
                (h, i) => (
                  <th
                    key={h}
                    className={`border-b border-line py-1.5 pr-2.5 font-medium ${i > 0 && i < 6 ? "text-right" : "text-left"}`}
                  >
                    {h}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {L.cases.map((c, i) => (
              <tr key={c.k}>
                <td className="border-b border-line py-1.5 pr-2.5">
                  <span
                    className="mr-1.5 inline-block size-2.5 rounded-sm align-[-1px]"
                    style={{ background: `var(--s${i + 1})` }}
                  />
                  {CASE_LABEL[c.k]} · {fmt(c.vin, 2)} V
                </td>
                <td className="num border-b border-line py-1.5 pr-2.5 text-right">
                  {fmt(c.D * 100, 1)} %
                </td>
                <td className="num border-b border-line py-1.5 pr-2.5 text-right">{fHz(c.fc)}</td>
                <td className="num border-b border-line py-1.5 pr-2.5 text-right">
                  {c.fc ? fmt((c.fc / L.fsw) * 100, 1) : "—"} %
                </td>
                <td className="num border-b border-line py-1.5 pr-2.5 text-right">
                  <Pill status={pmStatus(c.pm)}>{c.pm != null ? `${fmt(c.pm, 1)}°` : "—"}</Pill>
                </td>
                <td className="num border-b border-line py-1.5 pr-2.5 text-right">
                  {c.gm != null ? `${fmt(c.gm, 1)} dB` : "—"}
                </td>
                <td className="border-b border-line py-1.5">
                  {c.subharmonic ? "unstable inner loop" : c.valley ? "valley" : "peak"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ChartLabel title="Loop gain" right={<Legend items={legend} />} />
      <Chart
        label="Loop gain in dB versus frequency"
        className="h-64"
        deps={[r, snap]}
        build={(c) => {
          const b = base(c);
          return {
            ...b.option,
            tooltip: {
              ...b.option.tooltip,
              axisPointer: { type: "cross", label: { show: false } },
              formatter: tipFmt("dB"),
            },
            xAxis: freqAxis(b.axis),
            yAxis: { ...b.axis, type: "value", min: -60, max: 100, name: "dB", nameGap: 36 },
            series: series(c, "gain"),
          };
        }}
      />
      <ChartLabel title="Loop phase" right={<span>degrees</span>} />
      <Chart
        label="Loop phase in degrees versus frequency"
        className="h-64"
        deps={[r, snap]}
        build={(c) => {
          const b = base(c);
          return {
            ...b.option,
            tooltip: {
              ...b.option.tooltip,
              axisPointer: { type: "cross", label: { show: false } },
              formatter: tipFmt("°"),
            },
            xAxis: freqAxis(b.axis),
            yAxis: {
              ...b.axis,
              type: "value",
              min: -180,
              max: 180,
              interval: 45,
              name: "degrees",
              nameGap: 36,
            },
            series: series(c, "phase"),
          };
        }}
      />
      {formulas && (
        <details className="mt-3" open>
          <summary className="cursor-pointer text-[13px] font-semibold text-accent">
            Model equations, poles and zeros at V<sub>IN</sub> nom
          </summary>
          <p className="fx mt-2 px-2.5 py-1.5 text-[11.5px]">
            <Tx s={L.expression} />
          </p>
          <div className="overflow-x-auto">
            <table className="mt-2 w-full min-w-[420px] border-collapse text-[13px]">
              <thead>
                <tr className="text-[11px] uppercase tracking-wider text-muted">
                  <th className="border-b border-line py-1.5 pr-2.5 text-left font-medium">Term</th>
                  <th className="border-b border-line py-1.5 pr-2.5 text-left font-medium">
                    Formula
                  </th>
                  <th className="border-b border-line py-1.5 text-right font-medium">Value</th>
                </tr>
              </thead>
              <tbody>
                {L.equations.map(([t, f, v]) => (
                  <tr key={t}>
                    <td className="border-b border-line py-1.5 pr-2.5">{t}</td>
                    <td className="num border-b border-line py-1.5 pr-2.5 text-[11.5px]">
                      <Tx s={f} />
                    </td>
                    <td className="num border-b border-line py-1.5 text-right">{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </Panel>
  );
}

function tipFmt(unit: string) {
  return (ps: { seriesName: string; value: [number, number]; color: string }[]) => {
    const list = ps.filter((p) => p.seriesName !== "_marks" && p.value?.[1] != null);
    if (!list.length) return "";
    return (
      `${fTip(list[0].value[0])}<br/>` +
      list
        .map(
          (p) =>
            `<span style="color:${p.color}">●</span> ${p.seriesName}: ${p.value[1].toFixed(1)} ${unit}`,
        )
        .join("<br/>")
    );
  };
}

export function TransientPanel({ r }: { r: Analysis }) {
  const snap = useSnapshot((s) => s.snap);
  const st = r.step!; // rendered only for parts with a loop model
  const ok = Math.abs(st.peak) <= st.limit;
  const snapNom = snap?.result.loop?.cases.find((c) => c.k === "nom");
  const snapStep = snap?.result.step;
  return (
    <Panel
      id="step"
      title="Load step"
      sub={
        <>
          V<sub>OUT</sub> after a {fmt(st.di, 1)} A load increase at {CASE_LABEL[st.case]} (the case
          with the least phase margin), from the closed-loop output impedance. Linear model: it
          ignores current limit and the inductor's slew limit, (V<sub>IN</sub> − V<sub>OUT</sub>)/L,
          which matter for large, fast steps.
        </>
      }
      fx={[
        "Z_{OUT,closed}(f) = Z_{OUT,open}(f) / (1 + T(f)),  Z_{OUT,open} = R_{LOAD} ∥ Z_{COUT}",
        "Δv(t) = −ΔI · ∫ z_{closed}(τ) dτ, via inverse FFT",
      ]}
      right={
        <div className="flex flex-wrap gap-1.5 text-xs">
          <Pill status={ok ? "ok" : "warn"}>peak {fmt(st.peak, 1)} mV</Pill>
          <Pill>at {fmt(st.tPeak, 1)} µs</Pill>
          <Pill>±1 % in {fmt(st.settle, 0)} µs</Pill>
        </div>
      }
    >
      <ChartLabel
        title="Output voltage deviation"
        right={
          <Legend
            items={[
              { label: "ΔVOUT", color: "var(--s1)" },
              { label: `limit ±${fmt(st.limit, 0)} mV`, color: "var(--faint)", dash: true },
              ...(snap ? [{ label: snap.label, color: "var(--faint)", dash: true }] : []),
            ]}
          />
        }
      />
      <Chart
        label="Output voltage deviation after a load step"
        className="h-56"
        deps={[r, snap]}
        build={(c) => {
          const b = base(c);
          return {
            ...b.option,
            tooltip: { ...b.option.tooltip, valueFormatter: (v: number) => `${v.toFixed(2)} mV` },
            xAxis: {
              ...b.axis,
              type: "value",
              name: "time (µs)",
              nameGap: 26,
              min: Math.floor(st.t[0]),
              max: Math.ceil(st.t[st.t.length - 1]),
            },
            yAxis: { ...b.axis, type: "value", name: "mV", nameGap: 40 },
            series: [
              {
                name: "ΔVOUT",
                type: "line",
                showSymbol: false,
                data: st.t.map((t, i) => [t, st.v[i]]),
                lineStyle: { width: 2, color: c.series[0] },
                itemStyle: { color: c.series[0] },
                markLine: {
                  symbol: "none",
                  silent: true,
                  lineStyle: { color: c.faint, type: "dashed" },
                  label: { show: false },
                  data: [{ yAxis: -st.limit }, { yAxis: st.limit }],
                },
              },
              ...(snap && snapStep
                ? [
                    {
                      name: snap.label,
                      type: "line",
                      showSymbol: false,
                      data: snapStep.t.map((t, i) => [t, snapStep.v[i]]),
                      lineStyle: { width: 1.5, color: c.faint, type: "dashed" },
                      itemStyle: { color: c.faint },
                    },
                  ]
                : []),
            ],
          };
        }}
      />
      <ChartLabel
        title="Output impedance"
        right={
          <Legend
            items={[
              ...CASES.map((k, i) => ({
                label: `closed loop, ${CASE_LABEL[k]}`,
                color: `var(--s${i + 1})`,
              })),
              { label: "open loop", color: "var(--faint)", dash: true },
            ]}
          />
        }
      />
      <Chart
        label="Output impedance versus frequency"
        className="h-56"
        deps={[r, snapNom]}
        build={(c) => {
          const b = base(c);
          const L = r.loop!;
          return {
            ...b.option,
            tooltip: { ...b.option.tooltip, formatter: tipFmt("mΩ") },
            xAxis: freqAxis(b.axis),
            yAxis: { ...b.axis, type: "log", name: "mΩ", nameGap: 40 },
            series: [
              ...L.cases.map((cs, i) => ({
                name: `closed, ${CASE_LABEL[cs.k]}`,
                type: "line",
                showSymbol: false,
                data: L.f.map((f, j) => [f, cs.zcl[j]]),
                lineStyle: { width: 2, color: c.series[i] },
                itemStyle: { color: c.series[i] },
              })),
              {
                name: "open loop",
                type: "line",
                showSymbol: false,
                data: L.f.map((f, j) => [f, L.cases[1].zol[j]]),
                lineStyle: { width: 1.5, color: c.faint, type: "dashed" },
                itemStyle: { color: c.faint },
              },
              ...(L.zTarget
                ? [
                    {
                      name: "_marks",
                      type: "line",
                      data: [],
                      markLine: {
                        symbol: "none",
                        silent: true,
                        lineStyle: { color: c.accent, type: "dashed" },
                        label: {
                          color: c.muted,
                          fontSize: 10,
                          formatter: `target ΔV/ΔI ${L.zTarget.toFixed(1)} mΩ`,
                          position: "insideStartTop",
                        },
                        data: [{ yAxis: L.zTarget }],
                      },
                    },
                  ]
                : []),
            ],
          };
        }}
      />
    </Panel>
  );
}

/** For internally compensated parts (e.g. DCS-Control) TI publishes no small-signal model: say so plainly. */
export function NoLoopPanel({ r }: { r: Analysis }) {
  return (
    <Panel id="loop" title="Loop stability" sub={r.noLoop ?? ""}>
      <p className="m-0 text-[12.5px] text-muted">
        The stability checks for this part are the effective L and C<sub>OUT</sub> ranges in the
        design steps. Sweep and Monte Carlo still cover ripple, efficiency, losses and junction
        temperature.
      </p>
    </Panel>
  );
}
