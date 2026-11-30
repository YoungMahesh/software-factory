import { createElement } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import ScratchpadPage from "@/app/scratchpad/page";
import { createDashboard } from "@/lib/dashboard";
import { IssueEditor } from "@/lib/issue-editor";
import { renderWithDashboard } from "./support/render";
import { IssuesSection } from "@/components/scratchpad/issues-section";

const catalog = {
  org: "sFactory0",
  refreshed_at: null,
  repos: [
    { full_name: "sFactory0/app", name: "app", owner: "sFactory0" },
    { full_name: "sFactory0/software-factory", name: "software-factory", owner: "sFactory0" },
  ],
} as never;

// A real Issue Draft editor that has loaded an empty list, as it would after the section opens.
const issueEditor = new IssueEditor(async () => []);
beforeAll(() => issueEditor.start());

function dashboardWithDefaultRepository(default_repository: string | null) {
  return createDashboard({
    issueEditor,
    initial: {
      factorySettings: { settings: { default_repository } as never, catalog },
      scratchpadNotes: {
        catalog: { config_repo: "sFactory0/config", refreshed_at: null, raw_directory: "raw", raw: [{}, {}] as never },
      },
    },
  });
}

describe("Scratchpad sections", () => {
  it("opens on Issues with Raw one click away and no Ideas section", () => {
    const html = renderWithDashboard(createElement(ScratchpadPage), dashboardWithDefaultRepository("sFactory0/software-factory"));
    expect(html).toContain("scratchpad-subtab-issues");
    expect(html).toContain("scratchpad-subtab-raw");
    expect(html).toMatch(/id="scratchpad-subtab-issues"[^>]*aria-current="page"/);
    expect(html).toContain("Writing Model");
    expect(html).not.toMatch(/scratchpad-subtab-ideas|scratchpad-ideas-composer|Free AI Model|Saved Ideas/);
  });

  it("starts a new Issue Draft on the Default Repository", () => {
    const html = renderWithDashboard(
      createElement(IssuesSection),
      dashboardWithDefaultRepository("sFactory0/software-factory"),
    );
    expect(html).toMatch(/<option value="sFactory0\/software-factory" selected/);
    expect(html).not.toMatch(/<option value="" selected/);
    expect(html).not.toMatch(/<button[^>]*disabled=""[^>]*>New issue draft/);
  });

  it("keeps the repository choice empty when no Default Repository is set", () => {
    const html = renderWithDashboard(createElement(IssuesSection), dashboardWithDefaultRepository(null));
    expect(html).toMatch(/<option value="" selected/);
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>New issue draft/);
  });
});
