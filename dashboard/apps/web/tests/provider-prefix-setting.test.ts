import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ProviderManifestSchema } from "@dashboard/types";
import { PROVIDER_UI } from "@/components/provider-ui";

// The fixture is the backend's GET /api/providers (a Python test pins it to the route). Each pool Provider's
// prefix setting must be the Host Configuration key the manifest names, not a copy of it (ADR 0149, decision 4).
const manifest = ProviderManifestSchema.parse(JSON.parse(readFileSync(new URL("./fixtures/provider-manifest.json", import.meta.url), "utf8")));

describe("PROVIDER_UI prefix settings agree with the Provider manifest", () => {
  it("names the manifest's Host Configuration key for every Provider with a Sign-in Pool", () => {
    const pools = manifest.filter((entry) => entry.pool !== null);
    expect(pools.map((entry) => entry.id)).toEqual(["codex", "claude"]);
    for (const entry of pools) {
      const ui = PROVIDER_UI[entry.id as keyof typeof PROVIDER_UI];
      if (ui.kind !== "pool") throw new Error(`${entry.id} should be a pool page`);
      expect(ui.prefixSetting).toBe(entry.pool?.prefix_setting_key);
    }
  });
});
