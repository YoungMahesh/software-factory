import type { CheckStatus, HealthCheckResponse } from "./types.js";

/** A dependency probe. A thrown error or a rejected promise counts as `unavailable`. */
export type HealthCheck = () => CheckStatus | Promise<CheckStatus>;

export interface HealthHandlerOptions {
  /**
   * Longest a single check may take before it counts as `unavailable`. Default
   * 3000: shorter than the container health check's `timeout` (5 s), so a slow
   * dependency makes the response `degraded` in time instead of failing the probe.
   */
  timeoutMs?: number;
}

/** Must stay below the compose `healthcheck.timeout` of the payload `docker-compose.yml` (5 s). */
const DEFAULT_TIMEOUT_MS = 3000;

async function runCheck(
  check: HealthCheck,
  timeoutMs: number,
): Promise<CheckStatus> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<CheckStatus>((resolve) => {
    timer = setTimeout(() => resolve("unavailable"), timeoutMs);
  });
  try {
    const result = await Promise.race([
      Promise.resolve().then(check),
      timeout,
    ]);
    return result === "ok" ? "ok" : "unavailable";
  } catch {
    return "unavailable";
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Builds the `GET` handler for `/api/health`.
 *
 * The response is always HTTP 200 so a container health check, which fails on
 * HTTP errors only, never stops a Hosted App during a temporary outage of a
 * dependency. The body reports the outage: `status` is `degraded` when any
 * check is `unavailable`, and `ok` otherwise.
 *
 * The checks run in parallel and each is bounded by `timeoutMs` (default 3000,
 * below the container health check's 5 s timeout), so the worst case for the
 * handler is the slowest check, never the sum of the checks.
 *
 * @example
 * export const GET = createHealthHandler({ database: databaseCheck(db) });
 */
export function createHealthHandler(
  checks: Record<string, HealthCheck> = {},
  options: HealthHandlerOptions = {},
): () => Promise<Response> {
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  return async function GET() {
    const entries = await Promise.all(
      Object.entries(checks).map(
        async ([name, check]) =>
          [name, await runCheck(check, timeoutMs)] as const,
      ),
    );
    const results: Record<string, CheckStatus> = Object.fromEntries(entries);
    const degraded = Object.values(results).includes("unavailable");
    const body: HealthCheckResponse = {
      status: degraded ? "degraded" : "ok",
      uptime: process.uptime(),
      timestamp: new Date().toISOString(),
      environment: process.env.NODE_ENV ?? "development",
      checks: results,
    };
    return Response.json(body, {
      status: 200,
      headers: { "Cache-Control": "no-store" },
    });
  };
}
