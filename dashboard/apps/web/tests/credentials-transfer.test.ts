import { afterEach, describe, expect, it, vi } from "vitest";
import { exportCredentials, importCredentials } from "@/lib/dashboard/credentials-transfer";

afterEach(() => vi.unstubAllGlobals());
describe("Credentials Transfer", () => {
  it("posts re-entered credentials without caching and only downloads an encrypted file", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("-----BEGIN AGE ENCRYPTED FILE-----\nencrypted"));
    vi.stubGlobal("fetch", fetch);
    expect(await exportCredentials("dashboard-password", "long passphrase")).toContain("BEGIN AGE");
    const [path, request] = fetch.mock.calls[0];
    expect(path).toBe("/api/credentials-transfer/export");
    expect(request).toMatchObject({ method: "POST", cache: "no-store" });
    expect(JSON.parse(request.body)).toEqual({ login_password: "dashboard-password", passphrase: "long passphrase" });
  });
  it("refuses a plaintext response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"secret":"wrong response"}')));
    await expect(exportCredentials("password", "long passphrase")).rejects.toThrow("no encrypted file");
  });
  it("reports per-item import failures and Antigravity move warnings", async () => {
    const result = { items: [{ id: "0", kind: "Modal Profile", label: "work", outcome: "failed", detail: "Modal rejected this token." }], warnings: ["Remove Antigravity Sign-ins from the source Factory."] };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(result)));
    expect(await importCredentials("password", "long passphrase", "encrypted file")).toEqual(result);
  });
  it("shows a rejected re-login without pretending the import succeeded", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ detail: "The dashboard password is not correct." }, { status: 403 })));
    await expect(importCredentials("wrong", "long passphrase", "encrypted")).rejects.toThrow("dashboard password is not correct");
  });
});
