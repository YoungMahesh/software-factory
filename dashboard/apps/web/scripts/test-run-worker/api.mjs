// Backend client for the Testing Worker: claim, heartbeat and finish (ADR 0183).
// Every call uses the factory's Basic-Auth credentials and never sends secret values.

export class WorkerApiError extends Error {
  constructor(method, route, status, detail) {
    super(`${method} ${route} answered ${status}: ${detail}`);
    this.name = "WorkerApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function workerApi({baseUrl, username, password, fetchImpl = fetch, timeoutMs = 30_000}) {
  const authorization = `Basic ${Buffer.from(`${username}:${password}`).toString("base64")}`;

  async function call(method, route, body) {
    let response;
    try {
      response = await fetchImpl(new URL(route, baseUrl), {
        method,
        headers: {
          Authorization: authorization,
          ...(body === undefined ? {} : {"Content-Type": "application/json"}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch (error) {
      throw new WorkerApiError(method, route, 0, `unreachable: ${error.message}`);
    }
    const text = await response.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = text;
    }
    if (!response.ok) {
      const detail = data && typeof data === "object" ? (data.detail ?? JSON.stringify(data)) : String(data ?? "");
      throw new WorkerApiError(method, route, response.status, String(JSON.stringify(detail)).slice(0, 2000));
    }
    return data;
  }

  return {
    /** Returns the claimed run, or null when no run is queued. Also records worker presence. */
    claim: ({workerId, leaseSeconds, runnerImage}) =>
      call("POST", "/api/testing/worker/claim", {worker_id: workerId, lease_seconds: leaseSeconds, runner_image: runnerImage}),
    /** Renews the lease and returns {cancel_requested}. A 409 means this worker no longer owns the run. */
    heartbeat: (runId, {workerId, stage, stageMessage, stages}) =>
      call("POST", `/api/testing/runs/${encodeURIComponent(runId)}/heartbeat`, {
        worker_id: workerId,
        stage,
        stage_message: stageMessage,
        stages,
      }),
    /** Moves the run to its terminal status. Artifacts are names that were actually written. */
    finish: (runId, {workerId, outcome, report, artifacts, error}) =>
      call("POST", `/api/testing/runs/${encodeURIComponent(runId)}/finish`, {
        worker_id: workerId,
        outcome,
        report: report ?? null,
        artifacts: artifacts ?? [],
        error: error ?? null,
      }),
  };
}
