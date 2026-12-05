import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AutomationRunCanvas } from "@/components/automation-run-canvas";
import {
  DEMO_RUNS,
  orchestrationFromPayload,
  type AutomationCanvasPayload,
} from "@/lib/dashboard/automation-orchestration";

const render = (run: (typeof DEMO_RUNS)["running"]) =>
  renderToStaticMarkup(createElement(AutomationRunCanvas, { run, preview: true }));

describe("Automation run orchestration canvas", () => {
  it("shows the orchestrator, every delegated subtask, and the live review surface", () => {
    const html = render(DEMO_RUNS.running);
    expect(html).toContain("T3 Code Thread");
    expect(html).toContain("Subtask plan");
    expect(html).toContain("Map the dual-write path");
    expect(html).toContain("Write the migration regression test");
    expect(html).toContain("Move authority into the Orchestration Spec");
    expect(html).toContain("Update routes and transfer tests");
    expect(html).toContain("Verify one write, one read");
    expect(html).toContain("Live activity");
    expect(html).toContain("Review gate");
    expect(html).toContain("Design preview");
  });

  it("surfaces a needs-decision gate with the question the orchestrator is waiting on", () => {
    const html = render(DEMO_RUNS.needs_decision);
    expect(html).toContain("Needs decision");
    expect(html).toContain("Keep the old JSON fields for one release, or remove them now?");
    expect(html).toContain("Open in T3");
  });

  it("shows the published pull request and the final verification checks", () => {
    const html = render(DEMO_RUNS.completed);
    expect(html).toContain("Pull request opened");
    expect(html).toContain("https://github.com/sFactory0/software-factory/pull/999");
    expect(html).toContain("PR evidence");
  });

  it("maps a live shell payload without phases and keeps the thread status fallback", () => {
    const payload: AutomationCanvasPayload = {
      run: {
        id: "run-live",
        task_id: "task-live",
        status: "running",
        source: "manual",
        started_at: "2026-12-05T12:00:00Z",
        deadline_at: "2026-12-05T13:30:00Z",
        branch: "factory/automation-live",
        base_commit: "04fe602c1234",
        container_id: "factory-automation-run-live",
        thread_id: "thread-orc",
        orchestration: {
          captured_at: "2026-12-05T12:04:00Z",
          live: true,
          orchestrator: { thread_id: "thread-orc", status: "running", model: "gpt-6.2-sol", provider: "codex" },
          subtasks: [
            { id: "thread-map", title: "Map the path", status: "done", thread_id: "thread-map", role: "Lookup", model: "claude-haiku-5-5" },
            { id: "thread-move", title: "Move authority", status: "running", thread_id: "thread-move", role: "Default", model: "gpt-6.2-sol" },
          ],
          events: [{ at: "2026-12-05T12:02:00Z", kind: "delegate", actor: "Orchestrator", text: "Delegated the lookup." }],
        },
      },
      task: { name: "Live task", repo: "org/repo", branch: "main" },
    };

    const run = orchestrationFromPayload(payload);
    expect(run.live).toBe(true);
    expect(run.planPublished).toBe(false);
    expect(run.subtasks.map((task) => task.phase)).toEqual([null, null]);
    expect(run.subtasks.map((task) => task.status)).toEqual(["done", "running"]);
    expect(run.subtasks[1].dependsOn).toEqual([]);
    expect(run.review.checks[0].state).toBe("pending");

    const html = render(run);
    expect(html).toContain("No phase plan was published");
    expect(html).toContain("Completed");
    expect(html).toContain("In flight");
  });
});
