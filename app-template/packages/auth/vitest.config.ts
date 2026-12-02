import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    // A cold Docker image pull and Better Auth's password hashing are slow.
    testTimeout: 120_000,
    hookTimeout: 180_000,
  },
});
