import type { ReactNode } from "react";
import { Tx } from "../format";

export function Panel({
  id,
  title,
  sub,
  fx,
  right,
  children,
}: {
  id: string;
  title: string;
  sub?: ReactNode;
  fx?: string[];
  right?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      id={`p-${id}`}
      aria-labelledby={`h-${id}`}
      className="min-w-0 scroll-mt-[calc(var(--hdr,72px)+12px)] rounded-lg border border-line bg-surface px-4 pb-4 pt-3.5"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 id={`h-${id}`} className="m-0 font-display text-lg font-semibold">
          {title}
        </h2>
        {right}
      </div>
      {sub && <p className="mb-3 mt-0.5 max-w-[78ch] text-[12.5px] text-muted">{sub}</p>}
      {fx && fx.length > 0 && (
        <p className="fx mb-3 px-2.5 py-1.5 text-[11.5px]">
          {fx.map((f, i) => (
            <span key={i} className="block">
              <Tx s={f} />
            </span>
          ))}
        </p>
      )}
      {children}
    </section>
  );
}

export function ChartLabel({ title, right }: { title: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-1 mt-3 flex items-baseline justify-between gap-2.5 text-xs text-muted">
      <b className="text-[13px] font-semibold text-ink">{title}</b>
      {right}
    </div>
  );
}

export function Seg<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { v: T; label: ReactNode }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex overflow-hidden rounded-md border border-line"
    >
      {options.map((o) => (
        <button
          key={o.v}
          type="button"
          aria-pressed={value === o.v}
          onClick={() => onChange(o.v)}
          className="px-2.5 py-1 text-[12.5px] text-muted aria-pressed:bg-accent aria-pressed:text-accent-ink"
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export const Pill = ({
  status,
  children,
}: {
  status?: "ok" | "warn" | "bad";
  children: ReactNode;
}) => (
  <span
    className={
      "inline-block rounded-full px-2 py-px text-[11.5px] font-semibold " +
      (status === "ok"
        ? "bg-good-soft text-good"
        : status === "warn"
          ? "bg-warn-soft text-warn"
          : status === "bad"
            ? "bg-bad-soft text-bad"
            : "bg-surface-2 text-muted")
    }
  >
    {children}
  </span>
);
