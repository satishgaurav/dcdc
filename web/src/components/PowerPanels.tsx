import { useState } from "react";
import { CASE_LABEL, fmt } from "../text";
import { useSnapshot } from "../store";
import type { Analysis, CaseKey, LossParts } from "../types";
import { Chart, Legend } from "./Chart";
import { base } from "./chartkit";
import { ChartLabel, Panel, Seg } from "./Panel";

const CASES: CaseKey[] = ["min", "nom", "max"];
const caseLegend = CASES.map((k, i) => ({ label: CASE_LABEL[k], color: `var(--s${i + 1})` }));

export function WavePanel({ r }: { r: Analysis }) {
  const [k, setK] = useState<CaseKey>("nom");
  const w = r.waves[k];
  const below = w.ton < r.params.tonMin;
  return (
    <Panel
      id="wave"
      title="Switching waveforms"
      right={
        <Seg
          label="Input voltage for the waveforms"
          value={k}
          onChange={setK}
          options={CASES.map((c) => ({ v: c, label: CASE_LABEL[c] }))}
        />
      }
      sub={
        <>
          V<sub>IN</sub> {fmt(w.vin, 2)} V: duty {fmt(w.D * 100, 1)} %, on-time {fmt(w.ton, 0)} ns,
          ΔI<sub>L</sub> {fmt(w.ripple, 2)} A at full load.
          {below && (
            <b className="text-warn">
              {" "}
              Below the minimum on-time: expect pulse skipping or foldback.
            </b>
          )}
        </>
      }
    >
      <ChartLabel
        title={
          <>
            Switch node V<sub>SW</sub>
          </>
        }
        right={<span>volts</span>}
      />
      <Chart
        label="Switch node voltage over three periods"
        className="h-36"
        deps={[r, k]}
        build={(c) => {
          const b = base(c);
          const pts: [number, number][] = [];
          w.sw.slice(0, 3).forEach((p, i) => pts.push(p, w.swLow[i]));
          pts.push(w.sw[3]);
          return {
            ...b.option,
            grid: { ...b.option.grid, bottom: 24 },
            tooltip: { ...b.option.tooltip, valueFormatter: (v: number) => `${v.toFixed(2)} V` },
            xAxis: {
              ...b.axis,
              type: "value",
              min: 0,
              max: 3 * w.period,
              axisLabel: { ...b.axis.axisLabel, formatter: (v: number) => +v.toFixed(2) },
            },
            yAxis: { ...b.axis, type: "value", name: "V", nameGap: 36 },
            series: [
              {
                name: "VSW",
                type: "line",
                step: "start",
                showSymbol: false,
                data: pts,
                lineStyle: { width: 2, color: c.series[0] },
                itemStyle: { color: c.series[0] },
              },
            ],
          };
        }}
      />
      <ChartLabel
        title={
          <>
            Inductor current I<sub>L</sub>
          </>
        }
        right={<span>amps</span>}
      />
      <Chart
        label="Inductor current over three periods"
        className="h-36"
        deps={[r, k]}
        build={(c) => {
          const b = base(c);
          const lo = Math.min(...w.il.map((p) => p[1]));
          const hi = Math.max(...w.il.map((p) => p[1]));
          const pad = Math.max(0.1, (hi - lo) * 0.25);
          return {
            ...b.option,
            tooltip: { ...b.option.tooltip, valueFormatter: (v: number) => `${v.toFixed(3)} A` },
            xAxis: {
              ...b.axis,
              type: "value",
              min: 0,
              max: 3 * w.period,
              name: "time (µs)",
              nameGap: 26,
              axisLabel: { ...b.axis.axisLabel, formatter: (v: number) => +v.toFixed(2) },
            },
            yAxis: {
              ...b.axis,
              type: "value",
              min: +(lo - pad).toFixed(2),
              max: +(hi + pad).toFixed(2),
              name: "A",
              nameGap: 36,
            },
            series: [
              {
                name: "IL",
                type: "line",
                showSymbol: false,
                data: w.il,
                lineStyle: { width: 2, color: c.series[1] },
                itemStyle: { color: c.series[1] },
                markLine: {
                  symbol: "none",
                  silent: true,
                  lineStyle: { color: c.faint, type: "dashed" },
                  label: {
                    color: c.muted,
                    fontSize: 10,
                    formatter: "IOUT",
                    position: "insideEndTop",
                  },
                  data: [{ yAxis: r.params.iout }],
                },
              },
            ],
          };
        }}
      />
    </Panel>
  );
}

const PARTS: { k: keyof LossParts; label: string }[] = [
  { k: "hs", label: "Switch conduction" },
  { k: "ls", label: "Rectifier (FET or diode)" },
  { k: "sw", label: "Switching" },
  { k: "gate", label: "Gate charge" },
  { k: "iq", label: "Quiescent" },
  { k: "dcr", label: "Inductor DCR" },
];

export function LossPanel({ r }: { r: Analysis }) {
  const snap = useSnapshot((s) => s.snap);
  const used = PARTS.filter((p) => CASES.some((k) => r.breakdown[k][p.k] > 1e-4));
  const colors = (c: { series: string[]; faint: string; muted: string; accent: string }) => [
    c.series[0],
    c.series[1],
    c.series[2],
    c.series[3],
    c.muted,
    c.accent,
  ];
  return (
    <Panel
      id="loss"
      title="Losses and efficiency"
      sub={`Breakdown at full load and your maximum ambient (${r.taMax} °C); efficiency at ${r.taEff} °C ambient, as datasheets plot it. R_DS(on) follows the junction temperature, solved for each point.`}
      fx={[
        "P_{switch} = I_{L,rms}^{2} · D · R_{DS}(T_{J});  P_{rect} = I_{L,rms}^{2} · (1 − D) · R_{DS}(T_{J}), or V_{D} · I_{OUT} for a diode",
        "P_{SW} = ½ · V_{SW} · I_{L} · t_{sw} · f_{SW};  P_{gate} = V_{IN} · Q_{g} · f_{SW};  P_{DCR} = I_{L,rms}^{2} · DCR",
        "η = P_{OUT} / (P_{OUT} + P_{IC} + P_{D} + P_{DCR}),  T_{J} = T_{A} + P_{IC}(T_{J}) · R_{θJA}",
      ]}
    >
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <div className="min-w-0">
          <ChartLabel title="Loss breakdown" right={<span>watts</span>} />
          <Chart
            label="Loss breakdown by input voltage"
            className="h-60"
            deps={[r]}
            build={(c) => {
              const b = base(c);
              const col = colors(c);
              return {
                ...b.option,
                tooltip: {
                  ...b.option.tooltip,
                  trigger: "axis",
                  axisPointer: { type: "shadow" },
                  valueFormatter: (v: number) => `${v.toFixed(3)} W`,
                },
                legend: {
                  bottom: 0,
                  textStyle: { color: c.muted, fontSize: 11 },
                  itemWidth: 10,
                  itemHeight: 10,
                },
                grid: { ...b.option.grid, bottom: 64 },
                xAxis: {
                  ...b.axis,
                  type: "category",
                  data: CASES.map((k) => `${CASE_LABEL[k]} ${fmt(r.waves[k].vin, 1)} V`),
                },
                yAxis: { ...b.axis, type: "value", name: "W", nameGap: 36 },
                series: used.map((p) => ({
                  name: p.label,
                  type: "bar",
                  stack: "loss",
                  barWidth: "42%",
                  data: CASES.map((k) => +r.breakdown[k][p.k].toFixed(4)),
                  itemStyle: {
                    color: col[PARTS.indexOf(p)],
                    borderColor: c.surface,
                    borderWidth: 1,
                  },
                })),
              };
            }}
          />
        </div>
        <div className="min-w-0">
          <ChartLabel
            title={`Efficiency vs load at ${r.taEff} °C`}
            right={
              <Legend
                items={[
                  ...caseLegend,
                  ...(snap ? [{ label: snap.label, color: "var(--faint)", dash: true }] : []),
                ]}
              />
            }
          />
          <Chart
            label="Efficiency versus output current"
            className="h-60"
            deps={[r, snap]}
            build={(c) => {
              const b = base(c);
              const all = CASES.flatMap((k) => r.efficiency[k].map((p) => p[1]));
              return {
                ...b.option,
                tooltip: {
                  ...b.option.tooltip,
                  valueFormatter: (v: number) => `${v.toFixed(1)} %`,
                },
                xAxis: {
                  ...b.axis,
                  type: "value",
                  min: 0,
                  max: r.iRated,
                  name: "output current (A)",
                  nameGap: 26,
                },
                yAxis: {
                  ...b.axis,
                  type: "value",
                  min: Math.max(0, Math.floor(Math.min(...all) / 5) * 5),
                  max: 100,
                  name: "%",
                  nameGap: 36,
                },
                series: [
                  ...CASES.map((k, i) => ({
                    name: CASE_LABEL[k],
                    type: "line",
                    showSymbol: false,
                    data: r.efficiency[k],
                    lineStyle: { width: 2, color: c.series[i] },
                    itemStyle: { color: c.series[i] },
                  })),
                  ...(snap
                    ? [
                        {
                          name: snap.label,
                          type: "line",
                          showSymbol: false,
                          data: snap.result.efficiency.nom,
                          lineStyle: { width: 1.5, color: c.faint, type: "dashed" },
                          itemStyle: { color: c.faint },
                        },
                      ]
                    : []),
                ],
              };
            }}
          />
        </div>
      </div>
    </Panel>
  );
}

export function ThermalPanel({ r }: { r: Analysis }) {
  const m = r.opmap;
  return (
    <Panel
      id="thermal"
      title="Thermal"
      sub="Highest ambient that keeps the junction at its limit, and the junction temperature across your input and load range at your maximum ambient."
      fx={[
        "T_{A,max} = min(T_{J,max} − P_{IC} · R_{θJA}, T_{A,rating});  T_{J} = T_{A} + P_{IC} · R_{θJA}",
      ]}
    >
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <div className="min-w-0">
          <ChartLabel
            title="Thermal derating"
            right={
              <Legend
                items={[
                  ...caseLegend,
                  { label: "your max ambient", color: "var(--faint)", dash: true },
                ]}
              />
            }
          />
          <Chart
            label="Maximum ambient temperature versus output current"
            className="h-64"
            deps={[r]}
            build={(c) => {
              const b = base(c);
              return {
                ...b.option,
                tooltip: {
                  ...b.option.tooltip,
                  valueFormatter: (v: number) => `${v.toFixed(1)} °C`,
                },
                xAxis: {
                  ...b.axis,
                  type: "value",
                  min: 0,
                  max: r.iRated,
                  name: "output current (A)",
                  nameGap: 26,
                },
                yAxis: {
                  ...b.axis,
                  type: "value",
                  name: "max ambient (°C)",
                  nameGap: 40,
                  scale: true,
                },
                series: CASES.map((k, i) => ({
                  name: CASE_LABEL[k],
                  type: "line",
                  showSymbol: false,
                  data: r.thermal[k],
                  lineStyle: { width: 2, color: c.series[i] },
                  itemStyle: { color: c.series[i] },
                  markLine:
                    i === 0
                      ? {
                          symbol: "none",
                          silent: true,
                          lineStyle: { color: c.faint, type: "dashed" },
                          label: {
                            color: c.muted,
                            fontSize: 10,
                            formatter: `TA ${r.taMax} °C`,
                            position: "insideEndTop",
                          },
                          data: [{ yAxis: r.taMax }],
                        }
                      : undefined,
                })),
              };
            }}
          />
        </div>
        <div className="min-w-0">
          <ChartLabel
            title={
              <>
                Junction temperature at T<sub>A</sub> {r.taMax} °C
              </>
            }
            right={<span>°C</span>}
          />
          <Chart
            label="Junction temperature map over input voltage and output current"
            className="h-64"
            deps={[r]}
            build={(c) => {
              const b = base(c);
              const vals = m.tj.map((t) => t[2]).filter((v): v is number => v != null);
              return {
                ...b.option,
                tooltip: {
                  ...b.option.tooltip,
                  trigger: "item",
                  formatter: (p: { value: [number, number, number] }) =>
                    `VIN ${m.vin[p.value[0]].toFixed(2)} V, IOUT ${m.iout[p.value[1]].toFixed(2)} A<br/>` +
                    (m.tj.find((t) => t[0] === p.value[0] && t[1] === p.value[1])?.[2] == null
                      ? "thermal runaway"
                      : `TJ ${p.value[2].toFixed(0)} °C`),
                },
                grid: { ...b.option.grid, right: 70 },
                xAxis: {
                  ...b.axis,
                  type: "category",
                  data: m.vin.map((v) => v.toFixed(1)),
                  name: "input voltage (V)",
                  nameGap: 26,
                  splitArea: { show: false },
                },
                yAxis: {
                  ...b.axis,
                  type: "category",
                  data: m.iout.map((v) => v.toFixed(1)),
                  name: "output current (A)",
                  nameGap: 40,
                },
                visualMap: {
                  min: Math.min(...vals),
                  max: Math.max(m.tjMax, ...vals),
                  calculable: false,
                  orient: "vertical",
                  right: 4,
                  top: 10,
                  itemHeight: 140,
                  textStyle: { color: c.muted, fontSize: 10 },
                  // one warm sequential ramp: hotter is darker
                  inRange: { color: ["#fde3e7", "#f7aeb9", "#ec6a7d", "#c41230", "#7d0b1f"] },
                },
                series: [
                  {
                    type: "heatmap",
                    // runaway cells (no solution) are drawn in the top colour
                    data: m.tj.map((t) => [
                      t[0],
                      t[1],
                      t[2] == null ? Math.max(m.tjMax, ...vals) + 1 : +t[2].toFixed(1),
                    ]),
                    itemStyle: { borderColor: c.surface, borderWidth: 1 },
                  },
                ],
              };
            }}
          />
        </div>
      </div>
    </Panel>
  );
}

export function WindowPanel({ r }: { r: Analysis }) {
  const w = r.window;
  return (
    <Panel
      id="window"
      title="Constant-frequency window"
      sub="Highest switching frequency the part holds at each input voltage before minimum on-time (high VIN) or minimum off-time (low VIN) forces foldback or pulse skipping."
      fx={
        r.topology === "buck"
          ? [
              "On-time limit: f = V_{OUT} / (V_{IN} · t_{ON,min})",
              "Off-time limit: f = (V′ − V_{OUT}) / (V′ · t_{OFF,min}),  V′ = V_{IN} − I_{OUT}(R_{DS,HS} + DCR)",
            ]
          : [
              "On-time limit: f = D(V_{IN}) / t_{ON,min}",
              "Off-time limit: f = (1 − D(V_{IN})) / t_{OFF,min}",
            ]
      }
    >
      <Legend
        items={[
          { label: "on-time limit", color: "var(--s1)" },
          ...(w.toff.length ? [{ label: "off-time limit", color: "var(--s2)" }] : []),
          { label: "your fsw over your VIN range", color: "var(--accent)" },
        ]}
      />
      <Chart
        label="Maximum constant switching frequency versus input voltage"
        className="h-60"
        deps={[r]}
        build={(c) => {
          const b = base(c);
          const xs = [...w.ton, ...w.toff].map((p) => p[0]);
          return {
            ...b.option,
            tooltip: { ...b.option.tooltip, valueFormatter: (v: number) => `${v.toFixed(0)} kHz` },
            xAxis: {
              ...b.axis,
              type: "value",
              min: Math.floor(Math.min(...xs)),
              max: Math.ceil(Math.max(...xs)),
              name: "input voltage (V)",
              nameGap: 26,
            },
            yAxis: {
              ...b.axis,
              type: "value",
              min: 0,
              max: Math.ceil((w.fMax * 1.2) / 100) * 100,
              name: "max fsw (kHz)",
              nameGap: 40,
            },
            series: [
              {
                name: "on-time limit",
                type: "line",
                showSymbol: false,
                data: w.ton,
                lineStyle: { width: 2, color: c.series[0] },
                itemStyle: { color: c.series[0] },
              },
              ...(w.toff.length
                ? [
                    {
                      name: "off-time limit",
                      type: "line",
                      showSymbol: false,
                      data: w.toff,
                      lineStyle: { width: 2, color: c.series[1] },
                      itemStyle: { color: c.series[1] },
                    },
                  ]
                : []),
              {
                name: "your fsw",
                type: "line",
                symbol: "circle",
                symbolSize: 7,
                data: [
                  [w.vinMin, w.fsw],
                  [w.vinMax, w.fsw],
                ],
                lineStyle: { width: 3, color: c.accent },
                itemStyle: { color: c.accent },
              },
            ],
          };
        }}
      />
    </Panel>
  );
}
