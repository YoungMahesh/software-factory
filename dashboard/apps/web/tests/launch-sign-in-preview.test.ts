import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { FreshSandboxLaunchPayloadSchema, type SandboxSignInsPreview } from "@dashboard/types";
import { LaunchSignInPreview } from "@/components/modals/launch-sign-in-preview";
import { createSignInPreviewObserver, emptySignInPreview, signInPreviewScope, reviewedSignInPreview, type SignInPreviewView } from "@/lib/launch-sign-in-preview";

const preview: SandboxSignInsPreview = {
  claude: { configured: true, label: "A", saved_login: true, account: "person@example.com", fingerprint: "claude-revision" },
  codex: { configured: true, label: "C", saved_login: false, account: null, fingerprint: "codex-revision" },
};
const response = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

describe("launch Sign-in preview", () => {
  it("shows both provider labels, saved account, and manual sign-in", () => {
    const html = renderToStaticMarkup(createElement(LaunchSignInPreview, {
      view: { scope: signInPreviewScope("one"), loading: false, preview, error: "" },
      profile: "one", disabled: false, onRefresh: vi.fn(),
    }));
    expect(html).toContain("Claude · Sign-in A");
    expect(html).toContain("person@example.com");
    expect(html).toContain("Codex · Sign-in C");
    expect(html).toContain("Manual sign-in required");
  });

  it("distinguishes exhausted pools from unconfigured pools", () => {
    const html = renderToStaticMarkup(createElement(LaunchSignInPreview, {
      view: { scope: signInPreviewScope("one"), loading: false, error: "", preview: {
        claude: { ...preview.claude, label: null, saved_login: false, account: null },
        codex: { ...preview.codex, label: null, configured: false },
      } }, profile: "one", disabled: false, onRefresh: vi.fn(),
    }));
    expect(html).toContain("No available sign-in");
    expect(html).toContain("No Sign-in Pool configured");
  });

  it("invalidates the reviewed selection while refreshing and carries it in the launch contract", async () => {
    let view = emptySignInPreview;
    const pending = deferred<Response>();
    const request = vi.fn<typeof fetch>().mockResolvedValueOnce(response(preview)).mockReturnValueOnce(pending.promise);
    const observer = createSignInPreviewObserver(request, (next) => { view = next; });
    await observer.load("one", true);
    const reviewed = reviewedSignInPreview(view, "one");
    expect(FreshSandboxLaunchPayloadSchema.parse({ profile_preview: reviewed }).profile_preview).toEqual(preview);
    expect(request.mock.calls[0][0]).toBe("/api/sandboxes/launch-profiles?profile=one");
    expect(request.mock.calls[0][1]?.cache).toBe("no-store");
    const refresh = observer.load("one", true);
    expect(reviewedSignInPreview(view, "one")).toBeNull();
    pending.resolve(response(preview));
    await refresh;
    expect(reviewedSignInPreview(view, "one")).toEqual(preview);
  });

  it("ignores late scope responses and blocks old selections before the next effect runs", async () => {
    let view = emptySignInPreview;
    const pending = deferred<Response>();
    const request = vi.fn<typeof fetch>().mockReturnValueOnce(pending.promise).mockResolvedValueOnce(response(preview));
    const observer = createSignInPreviewObserver(request, (next) => { view = next; });
    const oldLoad = observer.load("one", true);
    const oldSignal = request.mock.calls[0][1]?.signal;
    await observer.load("two", true);
    pending.resolve(response({ ...preview, codex: { ...preview.codex, label: "A" } }));
    await oldLoad;
    expect(oldSignal?.aborted).toBe(true);
    expect(reviewedSignInPreview(view, "two")).toEqual(preview);
    expect(reviewedSignInPreview(view, "one")).toBeNull();
  });

  it("blocks launch on errors, supports retry, and does not read when T3 is disabled", async () => {
    let view = emptySignInPreview;
    const request = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response('{"detail":"Unavailable"}', { status: 503 }))
      .mockResolvedValueOnce(response(preview));
    const observer = createSignInPreviewObserver(request, (next) => { view = next; });
    await observer.load("one", true);
    expect(reviewedSignInPreview(view, "one")).toBeNull();
    expect(view.error).toContain("Unavailable");
    const html = renderToStaticMarkup(createElement(LaunchSignInPreview, {
      view, profile: "one", disabled: false, onRefresh: vi.fn(),
    }));
    expect(html).toContain('role="alert"');
    await observer.load("one", true);
    expect(reviewedSignInPreview(view, "one")).toEqual(preview);
    await observer.load("one", false);
    expect(request).toHaveBeenCalledTimes(2);
    expect(view.preview).toBeNull();
  });

  it("discards results after modal cleanup and rejects malformed backend responses", async () => {
    const publish = vi.fn<(view: SignInPreviewView) => void>();
    const pending = deferred<Response>();
    const request = vi.fn<typeof fetch>().mockReturnValueOnce(pending.promise).mockResolvedValueOnce(response({}));
    const observer = createSignInPreviewObserver(request, publish);
    const loading = observer.load("one", true);
    observer.cancel();
    pending.resolve(response(preview));
    await loading;
    expect(publish).toHaveBeenCalledTimes(1);
    await observer.load("one", true);
    expect(publish.mock.lastCall?.[0].preview).toBeNull();
    expect(publish.mock.lastCall?.[0].error).not.toBe("");
  });
});
