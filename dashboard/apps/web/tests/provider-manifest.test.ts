import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ProviderManifestSchema } from "@dashboard/types";

const fixture = JSON.parse(readFileSync(new URL("./fixtures/provider-manifest.json", import.meta.url), "utf8"));

describe("Provider manifest fixture", () => {
  it("is the shape GET /api/providers serves, in dashboard order", () => {
    const parsed = ProviderManifestSchema.parse(fixture);
    expect(parsed.map((entry) => entry.id)).toEqual(["codex", "claude", "antigravity", "opencode"]);
  });

  it("gives a Sign-in Pool only to Codex and Claude, with the A/B/C labels and the refresher on B", () => {
    for (const entry of fixture) {
      if (entry.id === "codex" || entry.id === "claude") {
        expect(entry.pool).toMatchObject({ labels: ["A", "B", "C"], sandbox_labels: ["A", "C"], refresher_label: "B" });
      } else {
        expect(entry.pool).toBeNull();
      }
    }
  });
});
