import clsx from "clsx";
import { Tx } from "../format";
import type { Analysis, Status } from "../types";
import { Panel } from "./Panel";

const ICON: Record<Status, string> = { ok: "✓", warn: "!", bad: "×" };

export function ChecksPanel({ r }: { r: Analysis }) {
  const n = { ok: 0, warn: 0, bad: 0 };
  r.checks.forEach((c) => n[c.status]++);
  return (
    <Panel
      id="checks"
      title="Design checks"
      sub={`${n.ok} passing, ${n.warn} to review, ${n.bad} failing. Each check re-runs when an input changes.`}
    >
      <div className="grid grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-1.5">
        {r.checks.map((c) => (
          <div
            key={c.title}
            className={clsx(
              "grid grid-cols-[20px_minmax(0,1fr)] items-start gap-x-2 gap-y-0.5 rounded-md border px-2.5 py-2",
              c.status === "ok" && "border-line bg-surface-2",
              c.status === "warn" && "border-transparent bg-warn-soft",
              c.status === "bad" && "border-transparent bg-bad-soft",
            )}
          >
            <i
              aria-label={c.status}
              className={clsx(
                "num mt-px grid size-[18px] place-items-center rounded-full text-[11px] font-semibold not-italic",
                c.status === "ok" && "bg-good-soft text-good",
                c.status === "warn" && "bg-warn text-surface",
                c.status === "bad" && "bg-bad text-surface",
              )}
            >
              {ICON[c.status]}
            </i>
            <b className="text-[13px] font-semibold">
              <Tx s={c.title} />
            </b>
            <small className="col-start-2 text-[11.5px] leading-snug text-muted">
              <Tx s={c.detail} />
            </small>
          </div>
        ))}
      </div>
    </Panel>
  );
}

export function BomPanel({ r }: { r: Analysis }) {
  return (
    <Panel
      id="bom"
      title="Bill of materials"
      sub="Values and minimum ratings for the current design. Check ceramic capacitors' DC-bias derating on the part's own curve."
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] border-collapse text-[13px]">
          <thead>
            <tr className="text-[11px] uppercase tracking-wider text-muted">
              {["Ref", "Function", "Value", "Rating", "Notes"].map((h) => (
                <th
                  key={h}
                  className={`border-b border-line py-1.5 pr-2.5 font-medium ${h === "Value" ? "text-right" : "text-left"}`}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {r.bom.map((row) => (
              <tr key={row[0]}>
                <td className="num border-b border-line py-1.5 pr-2.5 align-top">{row[0]}</td>
                <td className="border-b border-line py-1.5 pr-2.5 align-top">{row[1]}</td>
                <td className="num border-b border-line py-1.5 pr-2.5 text-right align-top">
                  {row[2]}
                </td>
                <td className="border-b border-line py-1.5 pr-2.5 align-top">{row[3]}</td>
                <td className="border-b border-line py-1.5 align-top">
                  <Tx s={row[4]} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

export function PresetNotes({ r }: { r: Analysis }) {
  return (
    <div className="text-xs text-muted">
      <p className="m-0">
        <b className="text-ink">{r.preset.title}.</b> Source: {r.preset.source}.
      </p>
      <ul className="m-0 mt-1 list-disc pl-4">
        {r.preset.notes.map((n) => (
          <li key={n}>
            <Tx s={n} />
          </li>
        ))}
      </ul>
    </div>
  );
}
