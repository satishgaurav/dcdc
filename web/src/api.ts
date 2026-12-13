import { callBrowser, EngineUnavailable } from "./engine";
import type {
  Analysis,
  Design,
  Library,
  McResult,
  Meta,
  PresetSummary,
  SweepResult,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  /** the design input the server rejected, when it names one */
  readonly field: string | null;

  constructor(status: number, message: string, field: string | null = null) {
    super(message);
    this.status = status;
    this.field = field;
  }
}

/** ``/api/x`` under the path the app is served from (``/`` locally, a sub-path when deployed behind one) */
const at = (path: string) => import.meta.env.BASE_URL + path.slice(1);

/** The error the server (or the browser engine) gives for a rejected design, from its ``{detail}`` body. */
function apiError(status: number, body: unknown, fallback: string): ApiError {
  let detail = fallback;
  let field: string | null = null;
  const d = (body as { detail?: unknown } | null)?.detail as
    | { message?: string; field?: string }
    | string
    | undefined;
  if (typeof d === "string") detail = d;
  else if (d?.message) {
    detail = d.message;
    field = d.field ?? null;
  } else if (d) detail = JSON.stringify(d);
  return new ApiError(status, detail, field);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(at(path), init);
  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      // not JSON - keep the status text
    }
    throw apiError(res.status, body, res.statusText);
  }
  return (await res.json()) as T;
}

/** A calculation: in the browser when its engine is loaded, otherwise (or if it fails) on the server. */
async function compute<T>(
  op: string,
  path: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const local = callBrowser(op, body, signal);
  if (local) {
    try {
      const out = await local;
      if (out.status === 200) return out.body as T;
      throw apiError(out.status, out.body, "cannot analyse this design");
    } catch (err) {
      if (!(err instanceof EngineUnavailable)) throw err;
    }
  }
  return request<T>(path, json(body, signal));
}

const json = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
  signal,
});

export const api = {
  presets: () => request<PresetSummary[]>("/api/presets"),
  meta: () => request<Meta>("/api/meta"),
  library: () => request<Library>("/api/library"),
  analyze: (d: Design, signal?: AbortSignal) =>
    compute<Analysis>("analyze", "/api/analyze", d, signal),
  sweep: (
    body: { design: Design; key: string; start: number; stop: number; n: number; log: boolean },
    signal?: AbortSignal,
  ) => compute<SweepResult>("sweep", "/api/sweep", body, signal),
  monteCarlo: (body: { design: Design; n: number; seed: number }, signal?: AbortSignal) =>
    compute<McResult>("montecarlo", "/api/montecarlo", body, signal),
};
