import { describe, expect, it } from "vitest";
import type { HostConfigItem } from "@dashboard/types";
import type { ModalProfilesState } from "@/lib/dashboard/connections";
import {
  blockedReason,
  evaluateChecklist,
  type ChecklistFacts,
} from "@/lib/dashboard/setup-checklist";

const item = (key: string, patch: Partial<HostConfigItem> = {}): HostConfigItem => ({
  key,
  label: key,
  type: "text",
  secret: false,
  exportable: true,
  configured: false,
  source: null,
  updated_at: null,
  value: null,
  ...patch,
});
const token = (configured: boolean) => item("gh_token", { secret: true, exportable: false, configured, hint: configured ? "…wxyz" : null });
const org = (configured: boolean) => item("gh_org_name", { configured, value: configured ? "acme" : null });
const stored = { name: "work", environment: "main", default: true, source: "saved", token_id_hint: "…a1b2", token_secret_hint: "…c3d4", updated_at: "x" } as const;

const facts = (patch: { hostStatus?: "idle" | "ready" | "unavailable"; github?: [boolean, boolean]; modal?: Partial<ModalProfilesState> }): ChecklistFacts => ({
  hostConfig: {
    status: patch.hostStatus ?? "ready",
    settings: [org(patch.github?.[1] ?? false)],
    credentials: [token(patch.github?.[0] ?? false)],
  },
  modalProfiles: { profiles: [], defaultName: null, status: "ready", ...patch.modal },
  toolsReport: { tools: [], available: false, status: "idle" },
});
const connectionIds = (f: ChecklistFacts) => evaluateChecklist(f).map((e) => e.id).filter((id) => id === "modal-profile" || id === "github");

describe("Connections in the Setup Checklist", () => {
  it("lists both items on a fresh install, Modal first, with titles an operator can act on", () => {
    const entries = evaluateChecklist(facts({}));
    expect(connectionIds(facts({}))).toEqual(["modal-profile", "github"]);
    expect(entries.filter((e) => ["modal-profile", "github"].includes(e.id)).map((e) => e.title)).toEqual([
      "Add a Modal Profile",
      "Connect GitHub",
    ]);
    for (const entry of entries.filter((e) => ["modal-profile", "github"].includes(e.id))) {
      expect(entry.action).toEqual({ label: "Open Connections", href: "/settings#settings-connections" });
      expect(entry.message).toMatch(/Connections/);
    }
  });

  it("drops each item once its Connection exists", () => {
    expect(connectionIds(facts({ modal: { profiles: [stored], defaultName: "work" } }))).toEqual(["github"]);
    expect(connectionIds(facts({ github: [true, true] }))).toEqual(["modal-profile"]);
    expect(connectionIds(facts({ github: [true, true], modal: { profiles: [stored], defaultName: "work" } }))).toEqual([]);
  });

  it("keeps Connect GitHub while either the token or the organization is missing", () => {
    expect(connectionIds(facts({ github: [true, false], modal: { profiles: [stored] } }))).toEqual(["github"]);
    expect(connectionIds(facts({ github: [false, true], modal: { profiles: [stored] } }))).toEqual(["github"]);
  });

  it("says nothing while a module has not loaded or could not be reached", () => {
    expect(connectionIds(facts({ hostStatus: "idle", modal: { status: "idle" } }))).toEqual([]);
    expect(connectionIds(facts({ hostStatus: "unavailable", modal: { status: "unavailable" } }))).toEqual([]);
  });

  it("explains each gated feature with the missing item's message", () => {
    const entries = evaluateChecklist(facts({}));
    expect(blockedReason(entries, "launch-sandbox")).toMatch(/Add a Modal Profile in Connections/);
    expect(blockedReason(entries, "repository-catalog")).toMatch(/GitHub token and your GitHub organization/);
    expect(blockedReason(entries, "scratchpad-issues")).toBe(blockedReason(entries, "repository-catalog"));
    const done = evaluateChecklist(facts({ github: [true, true], modal: { profiles: [stored] } }));
    for (const feature of ["launch-sandbox", "repository-catalog", "scratchpad-issues"]) expect(blockedReason(done, feature)).toBeNull();
  });
});
