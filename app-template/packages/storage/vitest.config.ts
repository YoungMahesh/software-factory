import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    // The suite starts a SeaweedFS container; the first write creates the bucket.
    testTimeout: 60_000,
    hookTimeout: 180_000,
  },
});
