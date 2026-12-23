import { useMemo, useState } from "react";
import { useLibrary } from "../hooks";
import { useDesign } from "../store";
import { fmt } from "../text";
import type { Analysis, Capacitor, Inductor } from "../types";

const th =
  "border-b border-line py-1 pr-2 text-left text-[10.5px] font-medium uppercase tracking-wider text-muted";
const td = "border-b border-line py-1 pr-2 align-top";
const useBtn =
  "rounded border border-accent px-1.5 py-px text-[11.5px] font-semibold text-accent hover:bg-accent hover:text-accent-ink";

function Shell({
  title,
  count,
  children,
}: {
  title: string;
  count: number;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mx-3.5 mb-2.5 rounded-md border border-dashed border-line">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between px-2.5 py-1.5 text-left text-[12.5px] font-semibold text-accent"
      >
        {title}
        <span className="num text-xs font-normal text-muted">
          {count} matching {open ? "−" : "+"}
        </span>
      </button>
      {open && <div className="overflow-x-auto px-2.5 pb-2">{children}</div>}
    </div>
  );
}

/** Inductance at the peak current, estimated from the datasheet's 30 %-drop saturation point. */
const lAtPeak = (p: Inductor, ipk: number) => p.L * (1 - 0.3 * Math.min(1, ipk / p.isat));

export function InductorPicker({ r }: { r: Analysis }) {
  const lib = useLibrary();
  const set = useDesign((s) => s.set);
  const n = r.needs;
  const rows = useMemo(() => {
    const all = lib.data?.inductors ?? [];
    return all
      .filter(
        (p) =>
          p.L >= n.lMin * 0.95 &&
          p.L <= n.lMax &&
          p.isat >= n.isat &&
          (p.irms40 ?? p.irms20 ?? 0) >= n.irms,
      )
      .map((p) => ({ p, loss: n.irms ** 2 * p.dcr * 1e-3 }))
      .sort((a, b) => a.loss - b.loss)
      .slice(0, 10);
  }, [lib.data, n]);
  return (
    <Shell title="Pick an inductor from the library" count={rows.length}>
      <p className="m-0 mb-1.5 text-[11.5px] text-muted">
        L from {fmt(n.lMin, 2)} to {fmt(n.lMax, 2)} µH, I<sub>sat</sub> ≥ {fmt(n.isat, 2)} A, I
        <sub>rms</sub> (40 °C rise) ≥ {fmt(n.irms, 2)} A; sorted by DCR loss. "Use" also sets L
        after derating from the part's 30 % saturation point (an estimate).
      </p>
      {rows.length === 0 ? (
        <p className="m-0 text-[12.5px] text-muted">
          No library part meets all three. Relax the ripple ratio or add parts with
          DCDC_LIBRARY_DIR.
        </p>
      ) : (
        <table className="w-full border-collapse text-[12.5px]">
          <thead>
            <tr>
              {["Part", "L µH", "DCR mΩ", "Isat A", "Irms A", "Loss W", ""].map((h) => (
                <th key={h} className={th}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ p, loss }) => (
              <tr key={p.pn}>
                <td className={td}>
                  <a
                    href={p.source.startsWith("http") ? p.source : undefined}
                    target="_blank"
                    rel="noreferrer"
                    className="num text-ink underline decoration-line underline-offset-2"
                    title={p.source}
                  >
                    {p.pn}
                  </a>
                  <span className="block text-[11px] text-muted">{p.mfr}</span>
                </td>
                <td className={`${td} num`}>{p.L}</td>
                <td className={`${td} num`}>{p.dcr}</td>
                <td className={`${td} num`}>{p.isat}</td>
                <td className={`${td} num`}>{p.irms40 ?? p.irms20}</td>
                <td className={`${td} num`}>{fmt(loss, 3)}</td>
                <td className={td}>
                  <button
                    type="button"
                    className={useBtn}
                    onClick={() => {
                      set("L", p.L);
                      set("Lder", +lAtPeak(p, n.ipk).toPrecision(3));
                      set("dcr", p.dcr);
                    }}
                  >
                    Use
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Shell>
  );
}

/** Effective capacitance at the working voltage when the library has a DC-bias point near it. */
function biasAt(c: Capacitor, v: number): number | null {
  const near = c.bias.find(([bv]) => Math.abs(bv - v) <= 0.2 * v);
  return near ? near[1] : null;
}

/** Parts needed for the capacitance (at the DC bias where known) and, for bulk parts, the ripple current. */
function needed(c: Capacitor, n: Analysis["needs"]): number {
  const per = biasAt(c, n.vCout) ?? c.C;
  const forC = Math.ceil(n.coReq / per);
  const forI = c.irms ? Math.ceil(n.coutRms / c.irms) : 1;
  return Math.max(1, forC, forI);
}

export function CapacitorPicker({ r }: { r: Analysis }) {
  const lib = useLibrary();
  const set = useDesign((s) => s.set);
  const n = r.needs;
  const [count, setCount] = useState<Record<string, number>>({});
  const rows = useMemo(
    () =>
      (lib.data?.capacitors ?? [])
        .filter((c) => c.V >= 1.2 * n.vCout)
        .map((c) => ({ c, q: needed(c, n) }))
        // fewest parts, then the lowest bank ESR
        .sort((a, b) => a.q - b.q || (a.c.esr ?? 99) / a.q - (b.c.esr ?? 99) / b.q)
        .slice(0, 12),
    [lib.data, n],
  );
  return (
    <Shell title="Pick output capacitors from the library" count={rows.length}>
      <p className="m-0 mb-1.5 text-[11.5px] text-muted">
        Rated at least 1.2 × V<sub>OUT</sub>; quantity covers {fmt(n.coReq, 1)} µF effective and{" "}
        {fmt(n.coutRms, 2)} A rms ripple. Sorted by part count, then bank ESR. Polymer parts are
        KEMET T520 (ESR at 100 kHz, ripple at 45 °C); ceramics are the few with DC-bias data from TI
        examples. Add your own parts with DCDC_LIBRARY_DIR.
      </p>
      <table className="w-full border-collapse text-[12.5px]">
        <thead>
          <tr>
            {["Part", "C µF", "V", "ESR mΩ", "Irms A", "Qty", ""].map((h) => (
              <th key={h} className={th}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(({ c, q: q0 }) => {
            const eff = biasAt(c, n.vCout);
            const q = count[c.pn] ?? q0;
            return (
              <tr key={c.pn}>
                <td className={td}>
                  <span title={c.source} className="num">
                    {c.pn}
                  </span>
                  <span className="block text-[11px] text-muted">
                    {c.mfr}, {c.type}
                    {c.case ? `, ${c.case}` : ""}
                    {eff != null && `, ${eff} µF at ${fmt(n.vCout, 1)} V`}
                  </span>
                </td>
                <td className={`${td} num`}>{c.C}</td>
                <td className={`${td} num`}>{c.V}</td>
                <td className={`${td} num`}>{c.esr ?? "—"}</td>
                <td className={`${td} num`}>{c.irms ?? "—"}</td>
                <td className={td}>
                  <input
                    aria-label={`Quantity of ${c.pn}`}
                    type="number"
                    min={1}
                    value={q}
                    onChange={(e) =>
                      setCount({ ...count, [c.pn]: Math.max(1, Number(e.target.value) || 1) })
                    }
                    className="num w-12 rounded border border-line bg-in-bg px-1 py-0.5 text-right text-[12px]"
                  />
                </td>
                <td className={td}>
                  <button
                    type="button"
                    className={useBtn}
                    onClick={() => {
                      if (c.type === "ceramic") {
                        set("coCer", +(q * c.C).toPrecision(4));
                        if (eff != null) set("coCerDer", +((1 - eff / c.C) * 100).toFixed(1));
                      } else {
                        set("coEl", +(q * c.C).toPrecision(4));
                        set("coElDer", 0);
                        if (c.esr != null) set("esr", +(c.esr / q).toPrecision(3));
                      }
                    }}
                  >
                    Use
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Shell>
  );
}
