import { createElement, type ComponentType, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ usePathname: () => "/sandboxes" }));

import { DashboardHost } from "@/components/dashboard-host";
import { createDashboard, type Dashboard } from "@/lib/dashboard";

describe("DashboardHost", () => {
  it("mounts its children with the shared viewports and renders pending feedback", () => {
    const dashboard = createDashboard({
      path: "/sandboxes",
      initial: {
        feedback: {
          toast: { id: 1, message: "Sandbox sb-1 terminated.", type: "success" },
          confirmation: { title: "Terminate Sandbox", message: "Sure?", destructive: true },
        },
      },
    });
    const Host = DashboardHost as ComponentType<{ dashboard: Dashboard; children?: ReactNode }>;
    const html = renderToStaticMarkup(
      createElement(Host, { dashboard }, createElement("p", null, "page body")),
    );
    expect(html).toContain("page body");
    expect(html).toContain("Sandbox sb-1 terminated.");
    expect(html).toContain("Terminate Sandbox");
  });
});
