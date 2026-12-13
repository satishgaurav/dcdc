// Where calculations run. The page starts on the server (over HTTP) and, in the background, loads the same
// Python engine into a Web Worker (engine.worker.ts). Once that is ready, analyze / sweep / Monte Carlo run in
// the browser with no network round trip. If it can't load (old browser, CDN blocked, ?engine=server), the
// server keeps doing the work.
import { useSyncExternalStore } from "react";
import type { FromWorker, ToWorker } from "./engine.worker";

export type EngineMode = "server" | "loading" | "browser";

let mode: EngineMode = "server";
const listeners = new Set<() => void>();
function setMode(m: EngineMode) {
  mode = m;
  listeners.forEach((l) => l());
}

/** Where calculations currently run, kept up to date. */
export const useEngineMode = () =>
  useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => mode,
  );

type Job = {
  op: string;
  body: string;
  signal?: AbortSignal;
  resolve: (text: string) => void;
  reject: (err: unknown) => void;
};

let worker: Worker | null = null;
let busy: { id: number; job: Job } | null = null;
let nextId = 1;
const queue: Job[] = [];

const aborted = () => new DOMException("superseded", "AbortError");

// one call at a time; a call whose result is no longer wanted (a newer edit) is dropped before it runs
function pump() {
  if (busy || !worker) return;
  let job: Job | undefined;
  while ((job = queue.shift())) {
    if (job.signal?.aborted) job.reject(aborted());
    else break;
  }
  if (!job) return;
  busy = { id: nextId++, job };
  worker.postMessage({ type: "call", id: busy.id, op: job.op, body: job.body } satisfies ToWorker);
}

function giveUp(message: string) {
  console.warn(`PowerStage: calculating on the server (${message})`);
  worker?.terminate();
  worker = null;
  setMode("server");
  const stranded = [...(busy ? [busy.job] : []), ...queue.splice(0)];
  busy = null;
  stranded.forEach((j) => j.reject(new EngineUnavailable()));
}

/** The browser engine can't take this call: send it to the server instead. */
export class EngineUnavailable extends Error {}

/** Load the engine into a worker in the background (once). */
export function startBrowserEngine(base: string): void {
  if (mode !== "server" || worker) return;
  if (new URLSearchParams(location.search).get("engine") === "server") return;
  if (typeof Worker === "undefined" || typeof WebAssembly === "undefined") return;
  setMode("loading");
  fetch(`${base}api/engine`)
    .then((r) => (r.ok ? (r.json() as Promise<{ bundle: string }>) : Promise.reject(r.status)))
    .then(({ bundle }) => {
      worker = new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module" });
      worker.onmessage = (e: MessageEvent<FromWorker>) => {
        const m = e.data;
        if (m.type === "ready") {
          setMode("browser");
          pump();
        } else if (m.type === "failed") giveUp(m.message);
        else if (busy && m.id === busy.id) {
          const { job } = busy;
          busy = null;
          if (m.type === "result") job.resolve(m.text);
          else {
            // an unexpected Python error on this design: let the server answer this one call
            console.warn("PowerStage: browser engine error, asking the server", m.message);
            job.reject(new EngineUnavailable());
          }
          pump();
        }
      };
      worker.onerror = (e) => giveUp(e.message || "worker error");
      worker.postMessage({
        type: "init",
        bundle: new URL(bundle, location.origin + base).href,
      } satisfies ToWorker);
    })
    .catch((err: unknown) => giveUp(`engine bundle unavailable: ${String(err)}`));
}

/** Run one operation in the browser: ``{status, body}`` as the server would answer, or null if not ready. */
export function callBrowser(
  op: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<{ status: number; body: unknown }> | null {
  if (mode !== "browser" || !worker) return null;
  return new Promise<string>((resolve, reject) => {
    queue.push({ op, body: JSON.stringify(body), signal, resolve, reject });
    pump();
  }).then((text) => JSON.parse(text) as { status: number; body: unknown });
}
