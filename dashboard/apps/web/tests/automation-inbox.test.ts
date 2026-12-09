import { createElement } from "react";
import { describe, expect, it, vi } from "vitest";
import AutomationInboxPage from "@/components/automation-inbox-page";
import { createDashboard } from "@/lib/dashboard";
import {
  createAutomationInbox,
  type RepositorySettings,
} from "@/lib/dashboard/automation-inbox";
import type { DependencyGraph } from "@/lib/dashboard/automation-dependency-graph";
import { deferred, renderWithDashboard } from "./support/render";

const snapshot: DependencyGraph = {
  repo: "org/repo",
  nodes: [],
  edges: [],
  cycles: [],
  mermaid: "flowchart LR",
  open_issues: 1,
  issues: [
    {
      number: 12,
      title: "Add Issues",
      state: "open",
      labels: ["ready-for-agent"],
      updated_at: "2026-12-01T10:00:00Z",
      url: "https://github.com/org/repo/issues/12",
      ready: true,
      blocked: false,
      in_cycle: false,
    },
  ],
  refreshed_at: "2026-12-01T12:00:00Z",
};

const settings: RepositorySettings = {
  repo: "org/repo",
  revision: 3,
  branch: "main",
  dockerfile: "",
  required_tools: [],
  required_checks: [["pytest", "-q"]],
  deadline_minutes: 45,
  models: [
    {
      provider: "opencode",
      sign_in_id: "opencode",
      model: "opencode-go/deepseek-v4.1-flash",
      options: { variant: "high" },
    },
  ],
  readiness: { ready: true, detail: "Runtime verified" },
};

const response = (data: unknown) => Response.json(data);
const snapshotResponse = (value: DependencyGraph | null = snapshot) =>
  response({ repo: "org/repo", snapshot: value });
const settingsResponse = (value: RepositorySettings | null = settings) =>
  response({ repo: "org/repo", settings: value });

describe("Issues snapshot domain module", () => {
  it("loads the retained snapshot and settings on repository selection without fetching GitHub", async () => {
    const request = vi.fn(async (url: string) =>
      url.startsWith("/api/automation-issue-snapshot")
        ? snapshotResponse()
        : settingsResponse(),
    );
    const inbox = createAutomationInbox({ request: request as typeof fetch });
    expect(request).not.toHaveBeenCalled();
    inbox.selectRepository("org/repo");
    await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    await vi.waitFor(() => expect(inbox.snapshot().snapshot).not.toBeNull());

    expect(request.mock.calls.map(([url]) => String(url))).toEqual(
      expect.arrayContaining([
        "/api/automation-issue-snapshot?repo=org%2Frepo",
        "/api/automation-repository-settings?repo=org%2Frepo",
      ]),
    );
    expect(request.mock.calls.some(([url]) => String(url).startsWith("/api/automation-issues"))).toBe(false);
    expect(inbox.snapshot().snapshot).toEqual(snapshot);
    expect(inbox.snapshot().settings).toEqual(settings);
    expect(inbox.snapshot().loading).toBe(false);
  });

  it("replaces List and Dependencies with one explicit Refresh and keeps the prior result on failure", async () => {
    const fresh = { ...snapshot, refreshed_at: "2026-12-07T08:00:00Z", open_issues: 2 };
    const request = vi.fn(async (url: string, init?: RequestInit) => {
      void init;
      if (url.startsWith("/api/automation-issue-snapshot/refresh")) {
        return response({ repo: "org/repo", snapshot: fresh });
      }
      return snapshotResponse();
    });
    const inbox = createAutomationInbox({ request: request as typeof fetch });
    inbox.selectRepository("org/repo");
    await vi.waitFor(() => expect(inbox.snapshot().snapshot).toEqual(snapshot));

    await inbox.refreshIssues();
    expect(inbox.snapshot().snapshot).toEqual(fresh);
    expect(inbox.snapshot().error).toBe("");
    expect(request.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true);

    const failing = vi.fn(async (url: string) => {
      if (url.startsWith("/api/automation-issue-snapshot/refresh")) {
        return Response.json({ detail: "GitHub request failed" }, { status: 502 });
      }
      return snapshotResponse(fresh);
    });
    const other = createAutomationInbox({ request: failing as typeof fetch });
    other.selectRepository("org/repo");
    await vi.waitFor(() => expect(other.snapshot().snapshot).toEqual(fresh));
    await other.refreshIssues();

    expect(other.snapshot().snapshot?.refreshed_at).toBe("2026-12-07T08:00:00Z");
    expect(other.snapshot().error).toContain("GitHub request failed");
  });

  it("saves repository settings without task fields and checks the shared runtime", async () => {
    const calls: Array<[string, RequestInit | undefined]> = [];
    const request = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push([url, init]);
      if (url.endsWith("/check")) {
        return settingsResponse({ ...settings, revision: 4 });
      }
      if (init?.method === "PUT") {
        return settingsResponse({ ...settings, revision: 4 });
      }
      return settingsResponse();
    });
    const inbox = createAutomationInbox({ request: request as typeof fetch });
    inbox.selectRepository("org/repo");
    await vi.waitFor(() => expect(inbox.snapshot().settings).not.toBeNull());

    await inbox.saveSettings({
      ...settings,
      models: [],
      branch: "trunk",
      deadline_minutes: 30,
    });
    const put = calls.find(([, init]) => init?.method === "PUT");
    const body = JSON.parse(String(put?.[1]?.body));
    expect(body).toMatchObject({
      repo: "org/repo",
      branch: "trunk",
      deadline_minutes: 30,
      models: [],
      required_checks: [["pytest", "-q"]],
    });
    expect(body).not.toHaveProperty("name");
    expect(body).not.toHaveProperty("schedule_time");
    expect(body).not.toHaveProperty("enabled");

    await inbox.checkSettings();
    expect(calls.some(([url, init]) =>
      url === "/api/automation-repository-settings/check" &&
      init?.method === "POST" &&
      String(init.body).includes('"repo":"org/repo"'),
    )).toBe(true);
  });

  it("drops a late snapshot from the previous repository", async () => {
    const stale = deferred<Response>();
    const request = vi.fn(async (url: string) => {
      if (String(url).includes("repo=org%2Fold")) return stale.promise;
      if (String(url).startsWith("/api/automation-issue-snapshot")) {
        return snapshotResponse(null);
      }
      return settingsResponse(null);
    });
    const inbox = createAutomationInbox({ request: request as typeof fetch });
    inbox.selectRepository("org/old");
    inbox.selectRepository("org/new");
    stale.resolve(snapshotResponse());
    await vi.waitFor(() => expect(inbox.snapshot().repo).toBe("org/new"));
    expect(inbox.snapshot().snapshot).toBeNull();
  });
});

describe("Issues page", () => {
  it("shows List and Dependencies as views of one snapshot with one Refresh action", () => {
    const html = renderWithDashboard(
      createElement(AutomationInboxPage),
      createDashboard({
        path: "/automations",
        initial: {
          automationInbox: { repo: "org/repo", snapshot },
          factorySettings: { settings: { default_repository: "org/repo" } as never },
        },
      }),
    );

    expect(html).toContain("Issues");
    expect(html).toContain("Refresh Issues");
    expect(html).toContain("Dependencies");
    expect(html).toContain("Only ready-for-agent");
    expect(html).toContain("Snapshot refreshed Dec 1, 2026");
    expect(html).toContain('href="/automations/issues/12?repo=org%2Frepo"');
    expect(html).not.toContain("Run issue");
    expect(html).not.toContain("Issue inbox");
  });

  it("shows the empty snapshot state without starting work", () => {
    const html = renderWithDashboard(
      createElement(AutomationInboxPage),
      createDashboard({
        path: "/automations",
        initial: {
          automationInbox: { repo: "org/repo", snapshot: null },
          factorySettings: { settings: { default_repository: "org/repo" } as never },
        },
      }),
    );

    expect(html).toContain("No saved Issue snapshot");
    expect(html).toContain("Refreshing never starts work");
    expect(html).not.toContain("Run issue");
  });
});
