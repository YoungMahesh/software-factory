import fs from "node:fs";
import { describe, expect, it } from "vitest";
import { DEFAULT_LOCAL_STORAGE } from "../src/index.js";
import { COMPOSE_FILE } from "./seaweedfs.js";

const compose = fs.readFileSync(COMPOSE_FILE, "utf8");

describe("payload/docker-compose.storage.yml", () => {
  it("pins the SeaweedFS image to a version tag", () => {
    const images = [...compose.matchAll(/^\s*image:\s*(\S+)/gm)].map((m) => m[1]);
    expect(images).toHaveLength(1);
    expect(images[0]).toMatch(/^chrislusf\/seaweedfs:\d+\.\d+$/);
  });

  it("serves the credentials and port the package defaults to", () => {
    expect(compose).toContain(`AWS_ACCESS_KEY_ID: ${DEFAULT_LOCAL_STORAGE.accessKeyId}`);
    expect(compose).toContain(`AWS_SECRET_ACCESS_KEY: ${DEFAULT_LOCAL_STORAGE.secretAccessKey}`);
    expect(new URL(DEFAULT_LOCAL_STORAGE.endpoint).port).toBe("8333");
    expect(compose).toContain(":-8333}:8333");
  });

  it("listens on the loopback interface only", () => {
    expect(compose).toMatch(/"127\.0\.0\.1:\$\{S3_LOCAL_PORT:-8333\}:8333"/);
  });
});
