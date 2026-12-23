import clsx from "clsx";
import { Camera, Copy, FileDown, FileUp, Moon, RotateCcw, Sigma, Sun, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Tx } from "../format";
import { plain } from "../text";
import { usePresets } from "../hooks";
import { useDesign, usePane, useSnapshot, useView, type Pane } from "../store";
import type { Analysis } from "../types";

const iconBtn =
  "inline-flex shrink-0 items-center gap-1.5 rounded-md border border-line bg-surface px-2 py-1.5 sm:px-2.5 text-[13px] font-medium text-ink hover:border-accent hover:text-accent aria-pressed:border-accent aria-pressed:bg-accent-soft";

function Btn({
  onClick,
  label,
  icon,
  pressed,
  children,
}: {
  onClick: () => void;
  label: string;
  icon: ReactNode;
  pressed?: boolean;
  children?: ReactNode;
}) {
  return (
    <button
      type="button"
      className={iconBtn}
      onClick={onClick}
      title={label}
      aria-label={label}
      aria-pressed={pressed}
    >
      {icon}
      {children && <span className="hidden 2xl:inline">{children}</span>}
    </button>
  );
}

const REPO = "https://github.com/satishgaurav/powerstage";

/** The GitHub mark (lucide dropped brand icons). */
function GitHubMark() {
  return (
    <svg width="15" height="15" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z" />
    </svg>
  );
}

export function Header({ r }: { r?: Analysis }) {
  const presets = usePresets();
  const { preset, setPreset, reset, load } = useDesign();
  const edits = useDesign((s) => s.edits[s.preset]);
  const { formulas, toggleFormulas, theme, cycleTheme } = useView();
  const { snap, take, clear } = useSnapshot();
  const { pane, setPane } = usePane();
  const file = useRef<HTMLInputElement>(null);
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    // the sticky input rail sits below the header, whatever its wrapped height
    const el = bar.current;
    if (!el) return;
    const ro = new ResizeObserver(() =>
      document.documentElement.style.setProperty("--hdr", `${el.offsetHeight}px`),
    );
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const [note, setNote] = useState("");
  const flash = (s: string) => {
    setNote(s);
    setTimeout(() => setNote(""), 1800);
  };

  const save = () => {
    const blob = new Blob([JSON.stringify({ preset, params: edits ?? {} }, null, 2)], {
      type: "application/json",
    });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${preset}-design.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const open = async (f: File) => {
    try {
      const d = JSON.parse(await f.text()) as { preset?: string; params?: Record<string, number> };
      if (!d.preset || !presets.data?.some((p) => p.id === d.preset))
        throw new Error("unknown preset");
      load(d.preset, d.params ?? {});
      flash(`Opened ${f.name}`);
    } catch (e) {
      flash(`Could not open ${f.name}: ${(e as Error).message}`);
    }
  };
  const copyBom = async () => {
    if (!r) return;
    const txt = [
      `${r.preset.name}: ${r.params.vinMin}–${r.params.vinMax} V in, ${r.params.vout} V / ${r.params.iout} A out`,
      "",
    ]
      .concat(r.bom.map((row) => row.filter(Boolean).map(plain).join("\t")))
      .join("\n");
    try {
      await navigator.clipboard.writeText(txt);
      flash("BOM copied");
    } catch {
      flash("Copy blocked by the browser");
    }
  };

  // the overall verdict leads; the rest keep the engine's order (design, then performance)
  const kpis = r
    ? [...r.kpis].sort((x, y) => +(y.label === "Checks") - +(x.label === "Checks"))
    : [];
  const checks = r?.kpis.find((k) => k.label === "Checks");
  const showChecks = () => {
    setPane("results");
    requestAnimationFrame(() =>
      document.getElementById("p-checks")?.scrollIntoView({ behavior: "smooth", block: "start" }),
    );
  };
  const choosePane = (p: Pane) => {
    setPane(p);
    window.scrollTo({ top: 0 });
  };

  return (
    <header ref={bar} className="sticky top-0 z-10 border-b border-line bg-surface">
      <div className="mx-auto flex max-w-[1700px] flex-col gap-2 px-3 py-2 sm:px-4 sm:py-2.5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="order-1 shrink-0">
            <h1 className="m-0 font-display text-[22px] font-bold leading-tight">
              dc<span className="text-accent">dc</span>
            </h1>
            <p className="m-0 hidden text-xs text-muted sm:block">Switching-converter designer</p>
          </div>
          <label className="order-3 flex w-full min-w-0 flex-col sm:order-2 sm:w-auto sm:max-w-[380px] sm:flex-1">
            <span className="hidden text-[10.5px] uppercase tracking-wider text-muted sm:block">
              Device
            </span>
            <select
              aria-label="Device preset"
              className="w-full min-w-0 rounded-md border border-line bg-in-bg px-2 py-1 font-display text-[15px] font-semibold text-ink focus:border-accent focus:outline-none"
              value={preset}
              onChange={(e) => {
                setPreset(e.target.value);
                clear();
              }}
            >
              <optgroup label="Explore a topology (no IC)">
                {presets.data
                  ?.filter((p) => p.generic)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.topologyLabel}
                    </option>
                  ))}
              </optgroup>
              <optgroup label="Devices">
                {presets.data
                  ?.filter((p) => !p.generic)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.topologyLabel}
                    </option>
                  ))}
              </optgroup>
            </select>
          </label>
          <div className="order-2 ml-auto flex items-center gap-1 sm:order-3 sm:gap-1.5">
            <Btn
              onClick={toggleFormulas}
              label={formulas ? "Hide formulas" : "Show formulas"}
              pressed={formulas}
              icon={<Sigma size={15} />}
            >
              Formulas
            </Btn>
            {snap ? (
              <Btn
                onClick={clear}
                label={`Clear comparison with ${snap.label}`}
                icon={<X size={15} />}
              >
                Clear {snap.label}
              </Btn>
            ) : (
              <Btn
                onClick={() =>
                  r &&
                  take(
                    `Snapshot ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`,
                    r,
                  )
                }
                label="Snapshot this design to compare against"
                icon={<Camera size={15} />}
              >
                Snapshot
              </Btn>
            )}
            <Btn onClick={copyBom} label="Copy bill of materials" icon={<Copy size={15} />}>
              BOM
            </Btn>
            <Btn onClick={save} label="Save design as JSON" icon={<FileDown size={15} />}>
              Save
            </Btn>
            <Btn
              onClick={() => file.current?.click()}
              label="Open a design JSON"
              icon={<FileUp size={15} />}
            >
              Open
            </Btn>
            <input
              ref={file}
              type="file"
              accept="application/json,.json"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void open(f);
                e.target.value = "";
              }}
            />
            <Btn
              onClick={reset}
              label="Reset to the preset's example design"
              icon={<RotateCcw size={15} />}
            >
              Reset
            </Btn>
            <Btn
              onClick={cycleTheme}
              label={`Theme: ${theme}`}
              icon={theme === "dark" ? <Moon size={15} /> : <Sun size={15} />}
            />
            <a
              href={REPO}
              target="_blank"
              rel="noreferrer"
              className={iconBtn}
              title="Source code on GitHub"
              aria-label="Source code on GitHub"
            >
              <GitHubMark />
              <span className="hidden 2xl:inline">GitHub</span>
            </a>
          </div>
        </div>
        {kpis.length > 0 && (
          <ul
            aria-label="Key results"
            className="-mx-3 m-0 flex list-none gap-1.5 overflow-x-auto px-3 pb-0.5 sm:-mx-4 sm:px-4 lg:mx-0 lg:grid lg:grid-cols-[repeat(auto-fit,minmax(112px,1fr))] lg:overflow-visible lg:px-0 lg:pb-0"
          >
            {kpis.map((k) => {
              const body = (
                <>
                  <small className="block truncate text-[10.5px] uppercase tracking-wider text-muted">
                    <Tx s={k.label} />
                  </small>
                  <b
                    className={clsx(
                      "num block whitespace-nowrap text-[13.5px] font-medium",
                      k.status === "ok" && "text-good",
                      k.status === "warn" && "text-warn",
                      k.status === "bad" && "text-bad",
                    )}
                  >
                    {k.value}
                  </b>
                </>
              );
              const tile = "min-w-[96px] rounded-md border bg-surface-2 px-2.5 py-1 text-left";
              return (
                <li key={k.label} className="shrink-0 lg:min-w-0">
                  {k.label === "Checks" ? (
                    <button
                      type="button"
                      onClick={showChecks}
                      title="Go to the design checks"
                      className={clsx(
                        tile,
                        "w-full cursor-pointer hover:border-accent",
                        k.status === "bad"
                          ? "border-bad"
                          : k.status === "warn"
                            ? "border-warn"
                            : "border-line",
                      )}
                    >
                      {body}
                    </button>
                  ) : (
                    <div className={clsx(tile, "border-line")}>{body}</div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        <div role="tablist" aria-label="Show" className="grid grid-cols-2 gap-1 lg:hidden">
          {(["inputs", "results"] as const).map((p) => (
            <button
              key={p}
              type="button"
              role="tab"
              aria-selected={pane === p}
              onClick={() => choosePane(p)}
              className="rounded-md border border-line px-3 py-1.5 text-[13px] font-semibold text-muted aria-selected:border-accent aria-selected:bg-accent aria-selected:text-accent-ink"
            >
              {p === "inputs" ? "Inputs" : `Results${checks ? ` · ${checks.value} checks` : ""}`}
            </button>
          ))}
        </div>
      </div>
      {note && (
        <div
          role="status"
          className="absolute right-4 top-full mt-2 rounded-md border border-line bg-surface px-3 py-1.5 text-[13px] shadow"
        >
          {note}
        </div>
      )}
    </header>
  );
}
