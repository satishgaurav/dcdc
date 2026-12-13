// The PowerStage engine in the browser: Pyodide (CPython on WebAssembly) with numpy, running the same Python
// package the server runs (fetched from the server as a zip). See engine.ts for the protocol.

/** Pinned Pyodide release; its numpy wheel comes from the same CDN folder. */
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";

interface Pyodide {
  loadPackage(names: string | string[]): Promise<void>;
  unpackArchive(buffer: Uint8Array, format: string, options?: { extractDir?: string }): void;
  runPython(code: string): unknown;
  globals: { get(name: string): unknown };
}

export type ToWorker =
  | { type: "init"; bundle: string }
  | { type: "call"; id: number; op: string; body: string };
export type FromWorker =
  | { type: "ready" }
  | { type: "failed"; message: string }
  | { type: "result"; id: number; text: string }
  | { type: "error"; id: number; message: string };

const ctx = self as unknown as {
  onmessage: ((e: MessageEvent<ToWorker>) => void) | null;
  postMessage(m: FromWorker): void;
};

let callJson: ((op: string, body: string) => string) | null = null;

async function init(bundle: string): Promise<void> {
  const mod = (await import(/* @vite-ignore */ `${PYODIDE}pyodide.mjs`)) as {
    loadPyodide(o: { indexURL: string }): Promise<Pyodide>;
  };
  const [py, zip] = await Promise.all([
    mod.loadPyodide({ indexURL: PYODIDE }).then(async (p) => {
      await p.loadPackage("numpy");
      return p;
    }),
    fetch(bundle).then((r) => {
      if (!r.ok) throw new Error(`engine bundle: HTTP ${r.status}`);
      return r.arrayBuffer();
    }),
  ]);
  py.unpackArchive(new Uint8Array(zip), "zip", { extractDir: "/engine" });
  py.runPython("import sys; sys.path.insert(0, '/engine'); import powerstage.service as _svc");
  callJson = py.runPython("_svc.call_json") as (op: string, body: string) => string;
  // warm up (imports, first-call caches) so the first real edit is as quick as the rest
  callJson("analyze", JSON.stringify({ preset: "explore_buck", params: {} }));
}

ctx.onmessage = (e) => {
  const m = e.data;
  if (m.type === "init") {
    init(m.bundle).then(
      () => ctx.postMessage({ type: "ready" }),
      (err: unknown) => ctx.postMessage({ type: "failed", message: String(err) }),
    );
  } else if (m.type === "call") {
    try {
      if (!callJson) throw new Error("engine not loaded");
      ctx.postMessage({ type: "result", id: m.id, text: callJson(m.op, m.body) });
    } catch (err) {
      ctx.postMessage({ type: "error", id: m.id, message: String(err) });
    }
  }
};
