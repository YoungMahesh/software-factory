import type { CheckStatus, HealthCheckResponse } from "./types.js";

/** A dependency probe. A thrown error or a rejected promise counts as `unavailable`. */
export type HealthCheck = () => CheckStatus | Promise<CheckStatus>;

export interface HealthHandlerOptions {
  /** Longest a single check may take before it counts as `unavailable`. Default 5000. */
  timeoutMs?: number;
}

const DEFAULT_TIMEOUT_MS = 5000;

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
