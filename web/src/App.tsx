import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { api, ApiError } from "./api";
import { Header } from "./components/Header";
import { LoopPanel, NoLoopPanel, TransientPanel } from "./components/LoopPanels";
import { LossPanel, ThermalPanel, WavePanel, WindowPanel } from "./components/PowerPanels";
import { Rail } from "./components/Rail";
import { SchematicPanel } from "./components/Schematic";
import { MonteCarloPanel, SweepPanel } from "./components/StudyPanels";
import { BomPanel, ChecksPanel, PresetNotes } from "./components/Summary";
import { useEngineMode } from "./engine";
import { useAnalysis, usePresets, useResolvedTheme } from "./hooks";
import { useDesign, usePane, useView } from "./store";

export default function App() {
  const theme = useResolvedTheme();
  const formulas = useView((s) => s.formulas);
  const pane = usePane((s) => s.pane);
  const presets = usePresets();
  const preset = useDesign((s) => s.preset);
  const edits = useDesign((s) => s.edits[s.preset]);
  const analysis = useAnalysis();
  const reset = useDesign((s) => s.reset);
  const engine = useEngineMode();
  const err = analysis.error as Error | null;
  const badField = err instanceof ApiError ? err.field : null;
  // with no result to show (e.g. a bad value saved before a reload), lay the steps out from the preset's
  // defaults so the offending input can still be corrected in place
  const shell = useQuery({
    queryKey: ["analyze-layout", preset],
    queryFn: () => api.analyze({ preset, params: {} }),
    enabled: !!err && !analysis.data,
    staleTime: Infinity,
  });
  const r = analysis.data;

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    root.classList.toggle("light", theme === "light");
  }, [theme]);

  // what the inputs show: the preset's defaults with the user's edits on top
  const params = useMemo(() => {
    const d = presets.data?.find((p) => p.id === preset)?.defaults ?? {};
    return { ...d, ...edits };
  }, [presets.data, preset, edits]);

  const stale = r && r.preset.id !== preset;
  return (
    <div className={clsx(!formulas && "no-fx")}>
      <Header r={stale ? undefined : r} />
      {err && (
        <div role="alert" className="mx-auto mt-3 max-w-[1700px] px-4">
          <p className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-bad bg-bad-soft px-3 py-2 text-[13px] text-bad">
            <span>
              {err.message}.{" "}
              {r && !stale
                ? "Showing the last result that worked."
                : "Fix the highlighted input to see results."}
            </span>
            <button
              type="button"
              onClick={reset}
              className="rounded border border-bad px-2 py-0.5 text-[12px] font-semibold hover:bg-bad hover:text-surface"
            >
              Reset this design
            </button>
          </p>
        </div>
      )}
      {(!r || stale) && err && shell.data ? (
        <main className="mx-auto grid max-w-[1700px] grid-cols-1 gap-4 px-3 pb-10 pt-3 sm:px-4 sm:pt-4 lg:grid-cols-[440px_minmax(0,1fr)] lg:items-start">
          <aside
            aria-label="Design inputs"
            className={clsx(
              "mx-auto w-full min-w-0 max-w-[680px] lg:max-w-none",
              pane === "results" && "hidden lg:block",
            )}
          >
            <Rail result={shell.data} params={params} badField={badField} />
          </aside>
          <p
            className={clsx(
              "m-0 p-8 text-center text-muted",
              pane === "inputs" && "hidden lg:block",
            )}
          >
            Results appear once every input is valid.
          </p>
        </main>
      ) : !r || stale ? (
        <p className="p-8 text-center text-muted">
          {presets.error
            ? "Can't reach the dcdc server. Start it with: uv run dcdc-web"
            : "Loading the design…"}
        </p>
      ) : (
        <main className="mx-auto grid max-w-[1700px] grid-cols-1 gap-4 px-3 pb-10 pt-3 sm:px-4 sm:pt-4 lg:grid-cols-[440px_minmax(0,1fr)] lg:items-start">
          <aside
            aria-label="Design inputs"
            className={clsx(
              "mx-auto w-full min-w-0 max-w-[680px] lg:sticky lg:max-w-none lg:top-[calc(var(--hdr,72px)+12px)] lg:max-h-[calc(100dvh-var(--hdr,72px)-24px)] lg:overflow-y-auto lg:pr-1.5",
              pane === "results" && "hidden lg:block",
            )}
          >
            <Rail result={r} params={params} badField={badField} />
          </aside>
          <div
            className={clsx(
              "min-w-0 flex-col gap-4",
              pane === "inputs" ? "hidden lg:flex" : "flex",
            )}
          >
            <PresetNotes r={r} />
            <ChecksPanel r={r} />
            {r.loop ? <LoopPanel r={r} /> : <NoLoopPanel r={r} />}
            {r.step && <TransientPanel r={r} />}
            <WavePanel r={r} />
            <LossPanel r={r} />
            <ThermalPanel r={r} />
            {/* parts with a fixed frequency and no on/off-time limits have no window to plot */}
            {(r.window.ton.length > 0 || r.window.toff.length > 0) && <WindowPanel r={r} />}
            <SweepPanel key={`sw-${r.preset.id}`} r={r} />
            <MonteCarloPanel key={`mc-${r.preset.id}`} r={r} />
            <SchematicPanel r={r} />
            <BomPanel r={r} />
            <p className="text-xs text-muted">
              dcdc {__APP_VERSION__}.{" "}
              {engine === "browser"
                ? "Calculating in your browser."
                : engine === "loading"
                  ? "Calculating on the server while the engine loads into your browser."
                  : "Calculating on the server."}{" "}
              Loop models are first-order approximations of the datasheet models; efficiency and
              thermal results are estimates. Verify the design on hardware.
            </p>
          </div>
        </main>
      )}
    </div>
  );
}
