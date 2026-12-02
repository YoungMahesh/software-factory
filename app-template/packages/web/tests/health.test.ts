import { describe, expect, it } from "vitest";
import { createHealthHandler } from "../src/index.js";
import type { HealthCheckResponse } from "../src/index.js";

async function call(handler: () => Promise<Response>) {
  const response = await handler();
  return { response, body: (await response.json()) as HealthCheckResponse };
}

describe("createHealthHandler", () => {
  it("reports ok with an empty checks map when no checks are given", async () => {
    const { response, body } = await call(createHealthHandler());
    expect(response.status).toBe(200);
    expect(body.status).toBe("ok");
    expect(body.checks).toEqual({});
    expect(typeof body.uptime).toBe("number");
    expect(Number.isNaN(Date.parse(body.timestamp))).toBe(false);
    expect(typeof body.environment).toBe("string");
  });

  it("reports ok when every check is ok", async () => {
    const { body } = await call(
      createHealthHandler({ database: () => "ok", storage: async (): Promise<"ok"> => "ok" }),
    );
    expect(body.status).toBe("ok");
    expect(body.checks).toEqual({ database: "ok", storage: "ok" });
  });

  it("answers 200 with degraded when a check is unavailable", async () => {
    const { response, body } = await call(
      createHealthHandler({
        database: () => "unavailable",
        storage: () => "ok",
      }),
    );
    expect(response.status).toBe(200);
    expect(body.status).toBe("degraded");
    expect(body.checks).toEqual({ database: "unavailable", storage: "ok" });
  });

  it("treats a throwing or rejecting check as unavailable", async () => {
    const { response, body } = await call(
      createHealthHandler({
        database: () => {
          throw new Error("down");
        },
        storage: () => Promise.reject(new Error("down")),
      }),
    );
    expect(response.status).toBe(200);
    expect(body.status).toBe("degraded");
    expect(body.checks).toEqual({
      database: "unavailable",
      storage: "unavailable",
    });
  });

  it("treats a check that exceeds the timeout as unavailable", async () => {
    const hang = () => new Promise<"ok">(() => {});
    const { response, body } = await call(
      createHealthHandler({ database: hang }, { timeoutMs: 20 }),
    );
    expect(response.status).toBe(200);
    expect(body.checks.database).toBe("unavailable");
  });

  it("treats an unexpected return value as unavailable", async () => {
    const { body } = await call(
      createHealthHandler({ database: (() => "yes") as never }),
    );
    expect(body.checks.database).toBe("unavailable");
  });

  it("is never cached", async () => {
    const { response } = await call(createHealthHandler());
    expect(response.headers.get("cache-control")).toBe("no-store");
  });
});
