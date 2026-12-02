import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import {
  DEFAULT_LOCAL_DATABASE_URL,
  resolveDatabaseConfig,
} from "../src/index.js";

let dir: string;
let caPath: string;

beforeAll(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "db-config-"));
  caPath = path.join(dir, "ca.crt");
  fs.writeFileSync(caPath, "-----BEGIN CERTIFICATE-----\nfake\n-----END CERTIFICATE-----\n");
});

afterAll(() => fs.rmSync(dir, { recursive: true, force: true }));

describe("resolveDatabaseConfig", () => {
  it("uses the Local Environment database when DATABASE_URL is unset", () => {
    const config = resolveDatabaseConfig({});
    expect(new URL(config.connectionString).hostname).toBe("localhost");
    expect(config.connectionString).toBe(
      new URL(DEFAULT_LOCAL_DATABASE_URL).toString(),
    );
    expect(config.ssl).toBeUndefined();
  });

  it("reads DATABASE_URL and does not use TLS without an ssl parameter", () => {
    const config = resolveDatabaseConfig({
      DATABASE_URL: "postgres://u:p@db.internal:5432/app",
      RESOURCE_PLANE_CA_CERT: caPath,
    });
    expect(config.connectionString).toBe("postgres://u:p@db.internal:5432/app");
    expect(config.ssl).toBeUndefined();
  });

  it("verifies against RESOURCE_PLANE_CA_CERT for sslmode=verify-full", () => {
    const config = resolveDatabaseConfig({
      DATABASE_URL: "postgres://u:p@db.internal:5432/app?sslmode=verify-full",
      RESOURCE_PLANE_CA_CERT: caPath,
    });
    expect(config.ssl?.rejectUnauthorized).toBe(true);
    expect(config.ssl?.ca).toContain("BEGIN CERTIFICATE");
    expect(config.connectionString).not.toContain("sslmode");
  });

  it("strips URL ssl parameters so they cannot override the CA", () => {
    const config = resolveDatabaseConfig({
      DATABASE_URL:
        "postgres://u:p@db:5432/app?sslmode=verify-full&sslrootcert=/nope&application_name=x",
      RESOURCE_PLANE_CA_CERT: caPath,
    });
    expect(config.connectionString).toBe(
      "postgres://u:p@db:5432/app?application_name=x",
    );
  });

  it("uses system trust for verify-full without a CA", () => {
    const config = resolveDatabaseConfig({
      DATABASE_URL: "postgres://u:p@db:5432/app?sslmode=verify-full",
    });
    expect(config.ssl).toEqual({ rejectUnauthorized: true });
  });

  it("does not verify the certificate for sslmode=require without a CA", () => {
    const config = resolveDatabaseConfig({
      DATABASE_URL: "postgres://u:p@db:5432/app?sslmode=require",
    });
    expect(config.ssl).toEqual({ rejectUnauthorized: false });
  });

  it("uses an sslrootcert parameter when no CA variable is set", () => {
    const config = resolveDatabaseConfig({
      DATABASE_URL: `postgres://u:p@db:5432/app?sslrootcert=${encodeURIComponent(caPath)}`,
    });
    expect(config.ssl?.rejectUnauthorized).toBe(true);
    expect(config.ssl?.ca).toContain("BEGIN CERTIFICATE");
  });

  it("does not use TLS for sslmode=disable", () => {
    const config = resolveDatabaseConfig({
      DATABASE_URL: "postgres://u:p@db:5432/app?sslmode=disable",
      RESOURCE_PLANE_CA_CERT: caPath,
    });
    expect(config.ssl).toBeUndefined();
    expect(config.connectionString).toBe("postgres://u:p@db:5432/app");
  });

  it("fails loudly when the CA file cannot be read", () => {
    expect(() =>
      resolveDatabaseConfig({
        DATABASE_URL: "postgres://u:p@db:5432/app?sslmode=verify-full",
        RESOURCE_PLANE_CA_CERT: path.join(dir, "missing.crt"),
      }),
    ).toThrow(/RESOURCE_PLANE_CA_CERT/);
  });
});
