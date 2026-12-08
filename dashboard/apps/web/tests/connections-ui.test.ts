import { createElement } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("section=connections"),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));
import type { HostConfigItem, ModalLoginAttempt, StoredModalProfile } from "@dashboard/types";
import BuilderPage from "@/app/page";
import ScratchpadPage from "@/app/scratchpad/page";
import SettingsPage from "@/app/settings/page";
import { createDashboard } from "@/lib/dashboard";
import { initialDraft } from "@/lib/dashboard/builder/draft";
import type { ModalProfilesState } from "@/lib/dashboard/connections";
import type { HostConfigState } from "@/lib/dashboard/host-config";
import { renderWithDashboard } from "./support/render";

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
const profile = (name: string, patch: Partial<StoredModalProfile> = {}): StoredModalProfile => ({
  name,
  environment: "main",
  default: false,
  source: "saved",
  token_id_hint: "…a1b2",
  token_secret_hint: "…c3d4",
  updated_at: "2026-12-01T10:00:00Z",
  ...patch,
});

const empty = (): HostConfigState => ({
  status: "ready",
  settings: [item("git_name", { label: "Git name" }), item("gh_org_name", { label: "GitHub organization", type: "github-org" })],
  credentials: [item("gh_token", { label: "GitHub token", type: "github-token", secret: true, exportable: false, hint: null })],
});
const connected = (): HostConfigState => ({
  status: "ready",
  settings: [item("git_name"), item("gh_org_name", { configured: true, source: "imported", value: "acme", updated_at: "2026-12-01T09:00:00Z" })],
  credentials: [item("gh_token", { secret: true, exportable: false, configured: true, source: "saved", hint: "…wxyz", updated_at: "2026-12-01T09:30:00Z" })],
});
const modal = (patch: Partial<ModalProfilesState> = {}): ModalProfilesState => ({ profiles: [], defaultName: null, status: "ready", login: null, ...patch });
const login = (patch: Partial<ModalLoginAttempt> = {}): ModalLoginAttempt => ({
  id: "attempt-1",
  name: "work",
  mode: "add",
  status: "waiting",
  url: "https://modal.com/token-flow/tf-test",
  error: null,
  expires_at: "2026-12-08T11:00:00Z",
  workspace: null,
  ...patch,
});

// The Builder starts with a prompt, so only a missing Connection can be what disables Create App.
const builder = { draft: { ...initialDraft(), prompt: "Build a habit tracker" } };
const render = (page: () => unknown, hostConfig: HostConfigState, connections: ModalProfilesState) =>
  renderWithDashboard(createElement(page as never), createDashboard({ initial: { hostConfig, connections, builder } }));
const control = (html: string, id: string) =>
  html.match(new RegExp(`<(?:input|textarea|button|summary|a)[^>]*id="${id}"[^>]*>`))?.[0] ?? "";

describe("Connections section", () => {
  it("with nothing configured loads, offers to add a profile and a token, and shows no secret", () => {
    const html = render(SettingsPage, empty(), modal());
    expect(html).toContain("No Modal Profile yet");
    expect(control(html, "modal-profile-connect")).toContain('disabled=""');
    expect(html).toContain("Advanced: paste a token instead");
    expect(control(html, "modal-profile-new-save")).toContain('disabled=""');
    expect(html).toContain("No token saved.");
    expect(control(html, "settings-github-token")).toContain('type="password"');
    expect(control(html, "settings-github-token-save")).toContain('disabled=""');
    expect(control(html, "settings-github-token-remove")).toBe("");
    expect(control(html, "modal-profile-new-token-secret")).toContain('type="password"');
  });

  it("lists stored profiles with the default marked, masked hints, and per-profile actions", () => {
    const html = render(SettingsPage, connected(), modal({ defaultName: "work", profiles: [profile("work", { default: true }), profile("play", { source: "imported" })] }));
    expect(html).toContain('data-modal-profile="work"');
    expect(html).toContain("…a1b2");
    expect(html).toContain("…c3d4");
    expect(html).toContain("Imported from the environment");
    expect(control(html, "modal-profile-work-default")).toBe("");
    expect(control(html, "modal-profile-play-default")).not.toBe("");
    expect(control(html, "modal-profile-play-replace")).not.toBe("");
    expect(control(html, "modal-profile-play-remove")).not.toBe("");
    expect(control(html, "modal-profile-play-reconnect")).not.toBe("");
  });

  it("shows a live modal.com sign-in with its link and cancel, and disables starting another", () => {
    const html = render(
      SettingsPage,
      connected(),
      modal({ login: login(), defaultName: "work", profiles: [profile("work", { default: true })] }),
    );
    expect(html).toContain('data-modal-login="waiting"');
    expect(control(html, "modal-login-url")).toContain('href="https://modal.com/token-flow/tf-test"');
    expect(control(html, "modal-login-cancel")).not.toBe("");
    expect(control(html, "modal-profile-connect")).toContain('disabled=""');
    expect(control(html, "modal-profile-work-reconnect")).toContain('disabled=""');
  });

  it("shows a failed sign-in with its fixed error and a dismiss action", () => {
    const html = render(
      SettingsPage,
      connected(),
      modal({ login: login({ status: "error", url: null, error: "Modal rejected this token ID and secret." }), defaultName: "work", profiles: [profile("work", { default: true })] }),
    );
    expect(html).toContain('data-modal-login="error"');
    expect(html).toContain("Modal rejected this token ID and secret.");
    expect(control(html, "modal-login-dismiss")).not.toBe("");
    expect(control(html, "modal-login-cancel")).toBe("");
  });

  it("shows the saved GitHub token only as a hint and the organization as a value", () => {
    const html = render(SettingsPage, connected(), modal());
    expect(html).toContain("Saved token");
    expect(html).toContain("…wxyz");
    expect(control(html, "settings-github-org")).toContain('value="acme"');
    expect(control(html, "settings-github-token")).toContain('value=""');
    expect(control(html, "settings-github-token-remove")).not.toBe("");
  });

  it("does not list the GitHub organization a second time under General's host defaults", () => {
    const html = render(SettingsPage, empty(), modal());
    expect(html).not.toContain('id="settings-host-gh_org_name"');
    expect(html).toContain('id="settings-github-org"');
  });

  it("says so, and offers a retry, when Modal Profiles cannot be loaded", () => {
    const html = render(SettingsPage, empty(), modal({ status: "unavailable" }));
    expect(html).toContain("Modal Profiles could not be loaded");
    expect(html).toContain("Try again");
  });
});

describe("gated features with nothing configured", () => {
  it("the Builder loads, shows the Setup Checklist items, disables Create App, and says what is missing", () => {
    const html = render(BuilderPage, empty(), modal());
    expect(html).toContain('data-checklist-item="modal-profile"');
    expect(html).toContain('data-checklist-item="github"');
    expect(html).toContain("Add a Modal Profile");
    expect(html).toContain("Connect GitHub");
    expect(control(html, "builder-submit-btn")).toContain('disabled=""');
    expect(html).toContain('data-blocked-feature="launch-sandbox"');
    expect(html).toContain('data-blocked-feature="repository-catalog"');
    expect(html).toContain('href="/settings?section=connections"');
  });

  it("the Scratchpad says GitHub is not connected", () => {
    const html = render(ScratchpadPage, empty(), modal({ profiles: [profile("work", { default: true })] }));
    expect(html).toContain('data-blocked-feature="scratchpad-issues"');
    expect(html).toMatch(/GitHub token and your GitHub organization/);
  });

  it("nothing is gated, and no checklist item shows, once both Connections exist", () => {
    const html = render(BuilderPage, connected(), modal({ defaultName: "work", profiles: [profile("work", { default: true })] }));
    expect(html).not.toContain("data-blocked-feature");
    expect(html).not.toContain('data-checklist-item="modal-profile"');
    expect(html).not.toContain('data-checklist-item="github"');
    expect(control(html, "builder-submit-btn")).not.toContain('disabled=""');
  });

  it("nothing is gated while the facts have not loaded", () => {
    const html = render(BuilderPage, { status: "idle", settings: [], credentials: [] }, modal({ status: "idle" }));
    expect(html).not.toContain("data-blocked-feature");
  });
});
