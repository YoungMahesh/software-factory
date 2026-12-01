import { describe, expect, it, vi } from "vitest";

const { proxyToControlPlane } = vi.hoisted(() => ({
  proxyToControlPlane: vi.fn(async () => Response.json({ ok: true })),
}));

vi.mock("@/lib/control-plane", () => ({ proxyToControlPlane }));

import { DELETE, POST, PUT } from "@/app/api/[...path]/route";

describe("dashboard API proxy route", () => {
  it("routes PUT requests to the control plane proxy", async () => {
    const request = new Request("http://localhost:3000/api/settings", {
      method: "PUT",
      body: JSON.stringify({ writing_model: "codex-luna" }),
    });
    const response = await PUT(request, { params: Promise.resolve({ path: ["settings"] }) });

    expect(response.status).toBe(200);
    expect(proxyToControlPlane).toHaveBeenCalledWith(request, ["settings"]);
  });

  it("routes the OpenCode Sign-in PUT, check POST, and DELETE requests to the control plane proxy", async () => {
    const context = (...path: string[]) => ({ params: Promise.resolve({ path }) });
    const put = new Request("http://localhost:3000/api/opencode-admin", { method: "PUT", body: JSON.stringify({ key: "k" }) });
    const check = new Request("http://localhost:3000/api/opencode-admin/check", { method: "POST" });
    const remove = new Request("http://localhost:3000/api/opencode-admin", { method: "DELETE" });
    expect((await PUT(put, context("opencode-admin"))).status).toBe(200);
    expect((await POST(check, context("opencode-admin", "check"))).status).toBe(200);
    expect((await DELETE(remove, context("opencode-admin"))).status).toBe(200);
    expect(proxyToControlPlane).toHaveBeenCalledWith(put, ["opencode-admin"]);
    expect(proxyToControlPlane).toHaveBeenCalledWith(check, ["opencode-admin", "check"]);
    expect(proxyToControlPlane).toHaveBeenCalledWith(remove, ["opencode-admin"]);
  });
});
