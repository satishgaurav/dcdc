import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { useDesign, useView } from "./store";
import type { Design } from "./types";

export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export const useLibrary = () =>
  useQuery({ queryKey: ["library"], queryFn: api.library, staleTime: Infinity });

export const usePresets = () =>
  useQuery({ queryKey: ["presets"], queryFn: api.presets, staleTime: Infinity });

/** The open design: the preset plus the user's edits on top of its defaults. */
export function useCurrentDesign(): Design {
  const preset = useDesign((s) => s.preset);
  const edits = useDesign((s) => s.edits[s.preset]);
  return useMemo(() => ({ preset, params: edits ?? {} }), [preset, edits]);
}

/** The full analysis of the open design, re-run (debounced) after every edit. */
export function useAnalysis() {
  const design = useDebounced(useCurrentDesign(), 60);
  return useQuery({
    queryKey: ["analyze", design],
    queryFn: ({ signal }) => api.analyze(design, signal),
    placeholderData: keepPreviousData,
    retry: false,
  });
}

/** The theme in effect: light unless dark was chosen. */
export function useResolvedTheme(): "light" | "dark" {
  return useView((s) => (s.theme === "dark" ? "dark" : "light"));
}
