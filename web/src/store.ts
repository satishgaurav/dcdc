import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { Analysis, Params } from "./types";

interface DesignState {
  preset: string;
  /** the user's edits per preset, so switching parts and back keeps each design */
  edits: Record<string, Params>;
  set: (key: string, value: number) => void;
  setPreset: (id: string) => void;
  reset: () => void;
  load: (preset: string, params: Params) => void;
}

export const useDesign = create<DesignState>()(
  persist(
    (set) => ({
      preset: "lm61460",
      edits: {},
      set: (key, value) =>
        set((s) => ({ edits: { ...s.edits, [s.preset]: { ...s.edits[s.preset], [key]: value } } })),
      setPreset: (id) => set({ preset: id }),
      reset: () => set((s) => ({ edits: { ...s.edits, [s.preset]: {} } })),
      load: (preset, params) => set((s) => ({ preset, edits: { ...s.edits, [preset]: params } })),
    }),
    { name: "powerstage-design", version: 1 },
  ),
);

export type Theme = "light" | "dark";

interface ViewState {
  formulas: boolean;
  theme: Theme;
  toggleFormulas: () => void;
  cycleTheme: () => void;
}

export const useView = create<ViewState>()(
  persist(
    (set) => ({
      formulas: true,
      theme: "light",
      toggleFormulas: () => set((v) => ({ formulas: !v.formulas })),
      cycleTheme: () =>
        set((v) => ({
          theme: v.theme === "dark" ? "light" : "dark",
        })),
    }),
    {
      name: "powerstage-view",
      version: 2,
      // version 1 also had a "system" theme (follow the device); it now means the default, light
      migrate: (saved) => {
        const v = saved as Partial<ViewState> & { theme?: string };
        return { ...v, theme: v.theme === "dark" ? "dark" : "light" } as ViewState;
      },
    },
  ),
);

/** On narrow screens the page shows one column at a time: the inputs or the results. Not persisted. */
export type Pane = "inputs" | "results";
export const usePane = create<{ pane: Pane; setPane: (pane: Pane) => void }>()((set) => ({
  pane: "inputs",
  setPane: (pane) => set({ pane }),
}));

/** A saved result shown as a dashed overlay (A/B compare). Not persisted. */
export const useSnapshot = create<{
  snap: { label: string; result: Analysis } | null;
  take: (label: string, result: Analysis) => void;
  clear: () => void;
}>()((set) => ({
  snap: null,
  take: (label, result) => set({ snap: { label, result } }),
  clear: () => set({ snap: null }),
}));
