import { createElement } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/dashboard-provider", () => ({
  useDashboard: () => ({ openSnapshotModal: vi.fn(), openLaunchFromSnapshotModal: vi.fn() }),
}));

import BuilderPage from "@/app/page";
import { createDashboard } from "@/lib/dashboard";
import { initialDraft } from "@/lib/dashboard/builder/draft";
import { renderWithDashboard } from "./support/render";

const app = (app_id: string, title: string) =>
  ({
    app_id,
    slug: app_id,
    title,
    prompt: "Build it",
    repo: null,
    branch: null,
    model: "gemini-4-hydrogen",
    status: "ready",
    runtime_status: "stopped",
    workspace_ready: true,
  }) as never;

describe("Builder page", () => {
  it("starts in new-app mode and lists the Builder Workspaces from Inventory", () => {
    const html = renderWithDashboard(
      createElement(BuilderPage),
      createDashboard({
        initial: { inventory: { apps: [app("a-1", "Todo App")] } },
      }),
    );
    expect(html).toContain("Todo App");
    expect(html).not.toContain('aria-label="Target branch"');
  });

  it("shows the repository and branch the Builder draft holds, such as the Default Repository", () => {
    const html = renderWithDashboard(
      createElement(BuilderPage),
      createDashboard({
        initial: {
          builder: { draft: { ...initialDraft(), repo: "sFactory0/software-factory", branch: "develop" } },
        },
      }),
    );
    expect(html).toContain("sFactory0/software-factory");
    expect(html).toMatch(/aria-label="Target branch"[^>]*value="develop"|value="develop"[^>]*aria-label="Target branch"/);
  });

  it("labels the launch button by mode, and shows progress while a launch is being sent", () => {
    const render = (builder: object) =>
      renderWithDashboard(createElement(BuilderPage), createDashboard({ initial: { builder } }));
    const newApp = render({ draft: initialDraft() });
    expect(newApp).toMatch(/id="builder-submit-btn"[\s\S]*Build App/);
    expect(newApp).toMatch(/id="builder-submit-btn"[^>]*disabled=""/);

    const repo = render({ draft: { ...initialDraft(), repo: "sFactory0/app" } });
    expect(repo).toMatch(/id="builder-submit-btn"[\s\S]*Open Repo/);
    expect(repo).not.toMatch(/id="builder-submit-btn"[^>]*disabled=""/);

    const sending = render({ draft: { ...initialDraft(), prompt: "go" }, submitting: true });
    expect(sending).toMatch(/id="builder-submit-btn"[\s\S]*Starting\.\.\./);
  });
});
