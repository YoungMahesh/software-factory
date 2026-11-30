import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { FreshSandboxLaunchPayloadSchema, type SandboxProfilesPreview } from "@dashboard/types";
import { LaunchProfilePreview } from "@/components/modals/launch-profile-preview";
import { createProfilePreviewObserver, emptyProfilePreview, profilePreviewScope, reviewedProfilePreview, type ProfilePreviewView } from "@/lib/launch-profile-preview";

const preview: SandboxProfilesPreview = {
  claude: { configured: true, label: "A", saved_login: true, account: "person@example.com", fingerprint: "claude-revision" },
  codex: { configured: true, label: "C", saved_login: false, account: null, fingerprint: "codex-revision" },
};
const response = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

describe("launch profile preview", () => {
  it("shows both provider labels, saved account, and manual sign-in", () => {
    const html = renderToStaticMarkup(createElement(LaunchProfilePreview, {
      view: { scope: profilePreviewScope("one", false), loading: false, preview, error: "" },
      profile: "one", testing: false, disabled: false, onRefresh: vi.fn(),
    }));
    expect(html).toContain("Claude · Profile A");
    expect(html).toContain("person@example.com");
    expect(html).toContain("Codex · Profile C");
    expect(html).toContain("Manual sign-in required");
  });

  it("distinguishes exhausted pools from unconfigured pools", () => {
    const html = renderToStaticMarkup(createElement(LaunchProfilePreview, {
      view: { scope: profilePreviewScope("one", false), loading: false, error: "", preview: {
        claude: { ...preview.claude, label: null, saved_login: false, account: null },
        codex: { ...preview.codex, label: null, configured: false },
      } }, profile: "one", testing: false, disabled: false, onRefresh: vi.fn(),
    }));
    expect(html).toContain("No available profile");
    expect(html).toContain("No profile pool configured");
  });

  it("invalidates the reviewed selection while refreshing and carries it in the launch contract", async () => {
    let view = emptyProfilePreview;
    const pending = deferred<Response>();
    const request = vi.fn<typeof fetch>().mockResolvedValueOnce(response(preview)).mockReturnValueOnce(pending.promise);
    const observer = createProfilePreviewObserver(request, (next) => { view = next; });
    await observer.load("one", true, true);
    const reviewed = reviewedProfilePreview(view, "one", true);
    expect(FreshSandboxLaunchPayloadSchema.parse({ profile_preview: reviewed }).profile_preview).toEqual(preview);
    expect(request.mock.calls[0][0]).toContain("testing=true&profile=one");
    expect(request.mock.calls[0][1]?.cache).toBe("no-store");
    const refresh = observer.load("one", true, true);
    expect(reviewedProfilePreview(view, "one", true)).toBeNull();
    pending.resolve(response(preview));
    await refresh;
    expect(reviewedProfilePreview(view, "one", true)).toEqual(preview);
  });

  it("ignores late scope responses and blocks old selections before the next effect runs", async () => {
    let view = emptyProfilePreview;
    const pending = deferred<Response>();
    const request = vi.fn<typeof fetch>().mockReturnValueOnce(pending.promise).mockResolvedValueOnce(response(preview));
    const observer = createProfilePreviewObserver(request, (next) => { view = next; });
    const oldLoad = observer.load("one", false, true);
    const oldSignal = request.mock.calls[0][1]?.signal;
    await observer.load("two", true, true);
    pending.resolve(response({ ...preview, codex: { ...preview.codex, label: "A" } }));
    await oldLoad;
    expect(oldSignal?.aborted).toBe(true);
    expect(reviewedProfilePreview(view, "two", true)).toEqual(preview);
    expect(reviewedProfilePreview(view, "one", false)).toBeNull();
    expect(reviewedProfilePreview(view, "two", false)).toBeNull();
  });

  it("blocks launch on errors, supports retry, and does not read when T3 is disabled", async () => {
    let view = emptyProfilePreview;
    const request = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response('{"detail":"Unavailable"}', { status: 503 }))
      .mockResolvedValueOnce(response(preview));
    const observer = createProfilePreviewObserver(request, (next) => { view = next; });
    await observer.load("one", false, true);
    expect(reviewedProfilePreview(view, "one", false)).toBeNull();
    expect(view.error).toContain("Unavailable");
    const html = renderToStaticMarkup(createElement(LaunchProfilePreview, {
      view, profile: "one", testing: false, disabled: false, onRefresh: vi.fn(),
    }));
    expect(html).toContain('role="alert"');
    await observer.load("one", false, true);
    expect(reviewedProfilePreview(view, "one", false)).toEqual(preview);
    await observer.load("one", false, false);
    expect(request).toHaveBeenCalledTimes(2);
    expect(view.preview).toBeNull();
  });

  it("discards results after modal cleanup and rejects malformed backend responses", async () => {
    const publish = vi.fn<(view: ProfilePreviewView) => void>();
    const pending = deferred<Response>();
    const request = vi.fn<typeof fetch>().mockReturnValueOnce(pending.promise).mockResolvedValueOnce(response({}));
    const observer = createProfilePreviewObserver(request, publish);
    const loading = observer.load("one", false, true);
    observer.cancel();
    pending.resolve(response(preview));
    await loading;
    expect(publish).toHaveBeenCalledTimes(1);
    await observer.load("one", false, true);
    expect(publish.mock.lastCall?.[0].preview).toBeNull();
    expect(publish.mock.lastCall?.[0].error).not.toBe("");
  });
});
