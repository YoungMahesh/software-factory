import { describe, expect, it } from "vitest";
import type { ApiResponse, HealthCheckResponse } from "../src/index.js";

describe("Shared Types Contract", () => {
  it("validates ApiResponse structure", () => {
    const successResponse: ApiResponse<{ message: string }> = {
      success: true,
      data: { message: "pong" },
    };
    expect(successResponse.success).toBe(true);
    expect(successResponse.data?.message).toBe("pong");
  });

  it("validates HealthCheckResponse structure including checks", () => {
    const health: HealthCheckResponse = {
      status: "degraded",
      uptime: 120,
      timestamp: new Date().toISOString(),
      environment: "test",
      checks: { database: "unavailable" },
    };
    expect(health.checks.database).toBe("unavailable");
  });
});
