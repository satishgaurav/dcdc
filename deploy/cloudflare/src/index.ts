import { DurableObject } from "cloudflare:workers";

interface Env {
  DCDC: DurableObjectNamespace<Dcdc>;
  CF_VERSION_METADATA: WorkerVersionMetadata;
}

const PREFIX = "/dcdc";
// where the app lived as PowerStage: old links and bookmarks are sent to the same page under PREFIX
const OLD_PREFIX = "/tool/powerstage";
const PORT = 8080;
// stop the container after an idle hour; the next visit starts it again (a few seconds)
const INACTIVITY_TIMEOUT_MS = 60 * 60 * 1000;

/** The dcdc container (the repo's Dockerfile): FastAPI serving the API and the built UI on :8080. */
export class Dcdc extends DurableObject<Env> {
  private starting: Promise<void> | undefined;
  // set once the container answered its health check; requests then go straight through
  private ready = false;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    const container = ctx.container!;
    if (container.running) {
      void ctx.blockConcurrencyWhile(() => container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS));
    }
  }

  async fetch(request: Request): Promise<Response> {
    if (!this.ready || !this.ctx.container!.running) {
      this.ready = false;
      // concurrent requests share one start-up and readiness check
      this.starting ??= this.startAndWait().finally(() => {
        this.starting = undefined;
      });
      await this.starting;
      this.ready = true;
    }

    const url = new URL(request.url);
    url.protocol = "http:";
    url.host = "container";
    const forwarded = new Request(url, request);
    forwarded.headers.delete("host");
    try {
      return await this.ctx.container!.getTcpPort(PORT).fetch(forwarded);
    } catch (error) {
      this.ready = false; // the container went away: the next request starts it again
      throw error;
    }
  }

  private async startAndWait(): Promise<void> {
    const container = this.ctx.container!;
    if (!container.running) {
      container.start({ enableInternet: false });
    }
    await container.setInactivityTimeout(INACTIVITY_TIMEOUT_MS);

    const port = container.getTcpPort(PORT);
    let lastError: unknown;
    for (let attempt = 0; attempt < 150; attempt++) {
      try {
        const res = await port.fetch("http://container/api/health", { signal: AbortSignal.timeout(1000) });
        await res.body?.cancel();
        if (!res.ok) throw new Error(`health check returned ${res.status}`);
        return;
      } catch (error) {
        lastError = error;
        await scheduler.wait(200);
      }
    }
    throw new Error(`dcdc did not come up on port ${PORT}`, { cause: lastError });
  }
}

/** The edge cache entry for a GET the container answers, or null to always ask the container. */
function cacheRule(url: URL, path: string, version: string): { key: string; edge: string; browser: string; type: string } | null {
  // the engine package for the browser: its URL carries its content hash, so it is the same file forever
  if (path === "/api/engine.zip" && url.searchParams.has("h")) {
    const immutable = "public, max-age=31536000, immutable";
    return { key: url.href, edge: immutable, browser: immutable, type: "application/zip" };
  }
  // data that only changes with a deploy. Kept briefly: just after a deploy the old container may still be
  // the one answering, and its answer must not outlive the rollout. Browsers revalidate (the zone's Browser
  // Cache TTL would otherwise stretch a short max-age to hours).
  if (["/api/presets", "/api/library", "/api/meta", "/api/about", "/api/engine"].includes(path))
    return {
      key: `${url.origin}${url.pathname}?v=${version}`,
      edge: "public, max-age=300",
      browser: "no-cache",
      type: "application/json",
    };
  return null;
}

function withCacheControl(res: Response, value: string): Response {
  const out = new Response(res.body, res);
  out.headers.set("Cache-Control", value);
  return out;
}

export default {
  async fetch(request, env, ctx): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname === OLD_PREFIX || url.pathname.startsWith(OLD_PREFIX + "/")) {
      url.pathname = PREFIX + (url.pathname.slice(OLD_PREFIX.length) || "/");
      return Response.redirect(url.toString(), 308);
    }
    // the UI loads its assets and API relative to /dcdc/, so the bare path needs the slash
    if (url.pathname === PREFIX) {
      url.pathname = PREFIX + "/";
      return Response.redirect(url.toString(), 301);
    }
    if (!url.pathname.startsWith(PREFIX + "/")) return new Response("Not found", { status: 404 });

    // the UI's files are static assets and never get here: this is the API
    const path = url.pathname.slice(PREFIX.length);
    const rule = request.method === "GET" ? cacheRule(url, path, env.CF_VERSION_METADATA.id) : null;
    const key = rule
      ? new Request(rule.key, { headers: { "Accept-Encoding": request.headers.get("Accept-Encoding") ?? "" } })
      : null;
    if (rule && key) {
      const hit = await caches.default.match(key);
      if (hit) return withCacheControl(hit, rule.browser);
    }

    url.pathname = path;
    let res: Response;
    try {
      res = await env.DCDC.getByName("main").fetch(new Request(url, request));
    } catch (error) {
      console.error("container request failed", error);
      return new Response("dcdc is starting up - please reload in a few seconds.", {
        status: 503,
        headers: { "Retry-After": "5" },
      });
    }
    // only what the route is meant to return (not, say, the old container's page for a route it lacks)
    if (rule && key && res.ok && (res.headers.get("Content-Type") ?? "").startsWith(rule.type)) {
      const stored = withCacheControl(res, rule.edge);
      ctx.waitUntil(caches.default.put(key, stored.clone()));
      return withCacheControl(stored, rule.browser);
    }
    return res;
  },
} satisfies ExportedHandler<Env>;
