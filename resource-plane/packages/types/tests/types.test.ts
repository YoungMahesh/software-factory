import { describe, it, expect } from "vitest";
import type { HealthCheckResponse, ServicesHealth } from "../src";

describe("Shared Types Contract", () => {
  it("validates ServicesHealth structure", () => {
    const services: ServicesHealth = {
      postgres: { name: "PostgreSQL", status: "healthy", port: 5432, containerRunning: true },
      seaweedfs: { name: "SeaweedFS", status: "healthy", port: 8333, containerRunning: true },
      resources_commit: null,
    };
    expect(services.postgres.status).toBe("healthy");
    expect(services.seaweedfs.status).toBe("healthy");
  });

  it("validates HealthCheckResponse structure", () => {
    const health: HealthCheckResponse = {
      status: "ok",
      uptime: 120,
      timestamp: new Date().toISOString(),
      environment: "test",
    };
    expect(health.status).toBe("ok");
  });
});
