import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OpenCodeSignInSchema, OpenCodeSignInViewSchema, type OpenCodeSignIn } from "@dashboard/types";
import { OpenCodeSignInCard, type OpenCodePending } from "@/components/opencode-sign-in-card";
import { OpenCodeSignInPage } from "@/components/opencode-sign-in-page";
import { OpenCodeSignInPanel } from "@/components/opencode-sign-in-panel";
import {
  OPENCODE_ADMIN_PATH, checkOpenCodeSignIn, loadOpenCodeSignIn, removeOpenCodeSignIn, saveOpenCodeKey,
} from "@/lib/opencode-sign-in";

const KEY = "sk-live-0123456789abcdef-secret";
const signIn: OpenCodeSignIn = {
  status: "signed_in", key_hint: "…cdef", imported: false,
  checked_at: "2026-12-01T10:00:00Z", detail: null, updated_at: "2026-12-01T09:00:00Z",
};
const noop = () => undefined;

function panel(view: { sign_in: OpenCodeSignIn | null } | null, extra: { error?: string; pending?: OpenCodePending; keyValue?: string } = {}) {
  return renderToStaticMarkup(createElement(OpenCodeSignInPanel, {
    view, error: "", pending: null, keyValue: "", onKeyChange: noop, onSave: noop, onCheck: noop, onRemove: noop, ...extra,
  }));
}

describe("OpenCode Sign-in view schema", () => {
  it("accepts no sign-in and every sign-in status", () => {
    expect(OpenCodeSignInViewSchema.parse({ sign_in: null }).sign_in).toBeNull();
    for (const status of ["unchecked", "signed_in", "sign_in_required"]) {
      expect(OpenCodeSignInViewSchema.parse({ sign_in: { ...signIn, status } }).sign_in?.status).toBe(status);
    }
    expect(OpenCodeSignInSchema.parse({ ...signIn, checked_at: null, detail: "No active OpenCode Go subscription." }).detail).toBe("No active OpenCode Go subscription.");
  });

  it("rejects an unknown status and a missing field, and drops anything that looks like a key", () => {
    expect(OpenCodeSignInSchema.safeParse({ ...signIn, status: "expired" }).success).toBe(false);
    expect(OpenCodeSignInSchema.safeParse({ ...signIn, key_hint: undefined }).success).toBe(false);
    expect(OpenCodeSignInViewSchema.safeParse({}).success).toBe(false);
    expect(JSON.stringify(OpenCodeSignInSchema.parse({ ...signIn, key: KEY }))).not.toContain(KEY);
  });
});

describe("OpenCode Sign-in requests", () => {
  const fetchMock = vi.fn();
  const reply = (body: unknown, status = 200) => fetchMock.mockResolvedValueOnce(Response.json(body, { status }));
  const stub = () => { fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); };
  afterEach(() => vi.unstubAllGlobals());

  it("loads the view with GET and no caching", async () => {
    stub();
    reply({ sign_in: signIn });
    const controller = new AbortController();
    expect((await loadOpenCodeSignIn(controller.signal)).sign_in?.key_hint).toBe("…cdef");
    expect(fetchMock).toHaveBeenCalledExactlyOnceWith("/api/opencode-admin", { cache: "no-store", signal: controller.signal });
  });

  it("saves with PUT and a JSON body holding only the trimmed key", async () => {
    stub();
    reply({ sign_in: signIn });
    expect((await saveOpenCodeKey(`  ${KEY}\n`)).sign_in?.status).toBe("signed_in");
    const [path, init] = fetchMock.mock.calls[0];
    expect(path).toBe(OPENCODE_ADMIN_PATH);
    expect(init).toMatchObject({ method: "PUT", headers: { "Content-Type": "application/json" }, cache: "no-store" });
    expect(JSON.parse(init.body)).toEqual({ key: KEY });
  });

  it("re-checks with POST to /check and removes with DELETE", async () => {
    stub();
    reply({ sign_in: { ...signIn, status: "sign_in_required", detail: "OpenCode rejected the API key." } });
    expect((await checkOpenCodeSignIn()).sign_in?.status).toBe("sign_in_required");
    expect(fetchMock).toHaveBeenLastCalledWith("/api/opencode-admin/check", { cache: "no-store", method: "POST" });

    reply({ removed: true });
    await removeOpenCodeSignIn();
    expect(fetchMock).toHaveBeenLastCalledWith("/api/opencode-admin", { cache: "no-store", method: "DELETE" });
  });

  it.each([[422, "OpenCode rejected the API key."], [409, "No active OpenCode Go subscription."], [503, "OpenCode is unavailable."]])(
    "throws the server detail for a %i response", async (status, detail) => {
      stub();
      reply({ detail }, status);
      await expect(saveOpenCodeKey(KEY)).rejects.toThrow(detail);
    });

  it("falls back to a status message when the error body has no detail", async () => {
    stub();
    fetchMock.mockResolvedValueOnce(new Response("upstream down", { status: 502 }));
    await expect(checkOpenCodeSignIn()).rejects.toThrow("Server error (502)");
  });
});

describe("OpenCode Sign-in panel", () => {
  it("explains the tab and links to the OpenCode console in a new tab without a referrer", () => {
    const html = panel(null);
    expect(html).toContain(">OpenCode Sign-in</h2>");
    expect(html).toContain("OpenCode Go API key");
    expect(html).toMatch(/<a [^>]*href="https:\/\/opencode\.ai\/console"[^>]*target="_blank"[^>]*rel="noreferrer"/);
    expect(html).not.toContain("<select");
    expect(html).not.toContain("modal-profile");
  });

  it("shows loading before the first answer and the empty state when nothing is saved", () => {
    const loading = panel(null);
    expect(loading).toContain("Loading OpenCode Sign-in…");
    expect(loading).toContain("Save sign-in");
    expect(loading).not.toContain("Check again");

    const empty = panel({ sign_in: null });
    expect(empty).toContain("No OpenCode sign-in saved. Paste an OpenCode Go API key to begin.");
    expect(empty).not.toContain("Loading OpenCode Sign-in");
    expect(empty).toContain("Save sign-in");
    expect(empty).not.toContain("Replace sign-in");
    expect(empty).not.toContain("Check again");
    expect(empty).not.toContain("Remove sign-in");
  });

  it("explains an imported key that has not been checked yet", () => {
    const html = panel({ sign_in: { ...signIn, status: "unchecked", imported: true, checked_at: null } });
    expect(html).toContain("Imported from the factory environment; not checked yet");
    expect(html).toContain("Factory environment (imported)");
    expect(html).toContain("…cdef");
    expect(html).toContain("Never");
    expect(html).toContain("Replace sign-in");
    expect(html).not.toContain("No OpenCode sign-in saved");
  });

  it("shows a verified sign-in with its hint, check time, and actions", () => {
    const html = panel({ sign_in: signIn });
    expect(html).toContain("Signed in");
    expect(html).toContain("…cdef");
    expect(html).toContain("Saved in the dashboard");
    expect(html).toContain('dateTime="2026-12-01T10:00:00Z"');
    expect(html).toContain('dateTime="2026-12-01T09:00:00Z"');
    expect(html).toContain("Replace sign-in");
    expect(html).toContain("Check again");
    expect(html).toContain("Remove sign-in");
    expect(html).not.toContain("Remove from Factory");
  });

  it("shows why a sign-in is required", () => {
    const html = panel({ sign_in: { ...signIn, status: "sign_in_required", detail: "No active OpenCode Go subscription." } });
    expect(html).toContain("Sign-in required");
    expect(html).toContain("No active OpenCode Go subscription.");
  });

  it("shows an inline alert for a failed action and no loading line", () => {
    const html = panel(null, { error: "OpenCode rejected the API key." });
    expect(html).toMatch(/role="alert"[^>]*>OpenCode rejected the API key\.</);
    expect(html).not.toContain("Loading OpenCode Sign-in");
  });

  it("keeps the key in a password field that blocks autofill, and never echoes the saved key", () => {
    const html = panel({ sign_in: signIn });
    expect(html).toMatch(/<input [^>]*id="opencode-key"[^>]*type="password"/);
    expect(html).toContain('autoComplete="off"');
    expect(html).toContain('value=""');
    expect(html).not.toContain(KEY);
    expect(panel({ sign_in: signIn }, { keyValue: " " })).toMatch(/<button [^>]*disabled=""[^>]*type="submit"/);
  });

  it("disables every action and names the one in flight", () => {
    const disabled = (html: string, label: string) => new RegExp(`<button[^>]*disabled=""[^>]*>${label}</button>`).test(html);
    const saving = panel({ sign_in: signIn }, { pending: "save", keyValue: KEY });
    expect(disabled(saving, "Saving…")).toBe(true);
    expect(disabled(saving, "Check again")).toBe(true);
    expect(disabled(saving, "Remove sign-in")).toBe(true);
    expect(disabled(panel({ sign_in: signIn }, { pending: "check" }), "Checking…")).toBe(true);
    const idle = panel({ sign_in: signIn }, { keyValue: KEY });
    expect(idle).toMatch(/<button class="[^"]*bg-primary[^"]*" type="submit">Replace sign-in<\/button>/);
    expect(disabled(idle, "Check again")).toBe(false);
  });
});

describe("OpenCode Sign-in card", () => {
  const card = (overrides: Partial<OpenCodeSignIn> = {}, pending: OpenCodePending = null) =>
    renderToStaticMarkup(createElement(OpenCodeSignInCard, { signIn: { ...signIn, ...overrides }, pending, onCheck: noop, onRemove: noop }));

  it("labels a key that was not imported and has not been checked", () => {
    expect(card({ status: "unchecked", checked_at: null })).toContain("Not checked yet");
  });

  it("only shows the removal confirmation after Remove sign-in is chosen", () => {
    expect(card()).not.toContain("Keep sign-in");
  });
});

describe("OpenCode Sign-in page", () => {
  it("renders the loading panel before any request, with no key and no sign-in details", () => {
    const html = renderToStaticMarkup(createElement(OpenCodeSignInPage));
    expect(html).toContain(">OpenCode Sign-in</h2>");
    expect(html).toContain("Loading OpenCode Sign-in…");
    expect(html).toContain("Save sign-in");
    expect(html).toContain('value=""');
  });
});
