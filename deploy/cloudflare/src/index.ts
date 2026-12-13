import { DurableObject } from "cloudflare:workers";

interface Env {
  POWERSTAGE: DurableObjectNamespace<PowerStage>;
  CF_VERSION_METADATA: WorkerVersionMetadata;
}

const PREFIX = "/tool/powerstage";
const PORT = 8080;
// stop the container after an idle hour; the next visit starts it again (a few seconds)
const INACTIVITY_TIMEOUT_MS = 60 * 60 * 1000;

/** The PowerStage container (the repo's Dockerfile): FastAPI serving the API and the built UI on :8080. */
export class PowerStage extends DurableObject<Env> {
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
    throw new Error(`PowerStage did not come up on port ${PORT}`, { cause: lastError });
  }
}

// browsers revalidate everything but hashed build files (the zone's Browser Cache TTL would otherwise stretch a
// short max-age to hours, and a stale page would ask for build files the new deploy no longer has)
const REVALIDATE = "no-cache";

/** How long the edge keeps a GET response, and what the browser is told, by path (after the prefix). */
function cachePolicy(path: string): { edge: string; browser: string } | null {
  // hashed build files never change under the same name
  if (path.startsWith("/assets/")) {
    const immutable = "public, max-age=31536000, immutable";
    return { edge: immutable, browser: immutable };
  }
  // data that only changes with a deploy (the edge key carries the deploy's version)
  if (
    path === "/api/presets" ||
    path === "/api/library" ||
    path === "/api/meta" ||
    path === "/api/about" ||
    path === "/api/engine"
  )
    return { edge: "public, max-age=86400", browser: REVALIDATE };
  // the engine package for the browser; its URL carries its hash, so browsers may keep it for good
  if (path === "/api/engine.zip") {
    const immutable = "public, max-age=31536000, immutable";
    return { edge: immutable, browser: immutable };
  }
  if (path === "/favicon.svg") return { edge: "public, max-age=86400", browser: REVALIDATE };
  // the page itself
  if (path === "/" || path === "/index.html") return { edge: "public, max-age=86400", browser: REVALIDATE };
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
    // the UI loads its assets and API relative to /tool/powerstage/, so the bare path needs the slash
    if (url.pathname === PREFIX) {
      url.pathname = PREFIX + "/";
      return Response.redirect(url.toString(), 301);
    }
    if (!url.pathname.startsWith(PREFIX + "/")) return new Response("Not found", { status: 404 });

    const path = url.pathname.slice(PREFIX.length);
    const policy = request.method === "GET" ? cachePolicy(path) : null;
    // the page ignores its query (?preset= is read in the browser), so every variant shares one entry
    const key = policy
      ? new Request(`${url.origin}${url.pathname}?v=${env.CF_VERSION_METADATA.id}`, {
          headers: { "Accept-Encoding": request.headers.get("Accept-Encoding") ?? "" },
        })
      : null;
    if (key) {
      const hit = await caches.default.match(key);
      if (hit) return withCacheControl(hit, policy!.browser);
    }

    url.pathname = path;
    let res: Response;
    try {
      res = await env.POWERSTAGE.getByName("main").fetch(new Request(url, request));
    } catch (error) {
      console.error("container request failed", error);
      return new Response("PowerStage is starting up - please reload in a few seconds.", {
        status: 503,
        headers: { "Retry-After": "5" },
      });
    }
    if (key && policy && res.ok) {
      const stored = withCacheControl(res, policy.edge);
      ctx.waitUntil(caches.default.put(key, stored.clone()));
      return withCacheControl(stored, policy.browser);
    }
    return res;
  },
} satisfies ExportedHandler<Env>;
