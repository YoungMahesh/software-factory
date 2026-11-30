import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { T3ConnectLink, T3ConnectView } from "@/lib/t3-connect";
import { createRoute } from "@/lib/dashboard/route";
import { createT3Connect } from "@/lib/dashboard/t3-connect";
import { deferred } from "./support/render";

const view = (patch: Partial<T3ConnectView> = {}): T3ConnectView => ({
  status: "signed_in",
  account: { user_id: "user-1", email: "operator@example.test" },
  attempt: null,
  links: [],
  ...patch,
});
const link = (sandbox_id: string, patch: Partial<T3ConnectLink> = {}): T3ConnectLink => ({
  sandbox_id,
  profile: null,
  name: null,
  status: "unlinked",
  desired: false,
  error_code: null,
  error: null,
  updated_at: "2026-11-30T10:00:00Z",
  ...patch,
});

type Reply = Response | Promise<Response>;
function stubFetch(handler: (url: string, init?: RequestInit) => Reply) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return handler(url, init);
  }));
  return calls;
}

function setup(path = "/sandboxes") {
  const route = createRoute(path);
  const notify = vi.fn();
  const t3 = createT3Connect({ route, notify });
  return { route, notify, t3 };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("T3 Connect on the Sandboxes route", () => {
  it("loads the account status when started on /sandboxes and only then", async () => {
    const calls = stubFetch(() => Response.json(view()));
    const { t3, route } = setup("/snapshots");
    const stop = t3.start();
    expect(calls).toHaveLength(0);

    route.set("/sandboxes");
    await vi.waitFor(() => expect(t3.snapshot().view.status).toBe("signed_in"));
    expect(calls.map((c) => c.url)).toEqual(["/api/t3-connect"]);
    stop();
  });

  it("does not fetch when asked off the route", async () => {
    const calls = stubFetch(() => Response.json(view()));
    const { t3 } = setup("/snapshots");
    await t3.refresh();
    expect(calls).toHaveLength(0);
  });

  it("ignores a status response that arrives after the operator left the route", async () => {
    const late = deferred<Response>();
    stubFetch(() => late.promise);
    const { t3, route } = setup();
    const stop = t3.start();
    route.set("/snapshots");
    late.resolve(Response.json(view()));
    await vi.advanceTimersByTimeAsync(0);
    expect(t3.snapshot().view.status).toBe("signed_out");
    stop();
  });

  it("reports an unavailable status once, with a readable message, and clears it on success", async () => {
    let healthy = false;
    stubFetch(() =>
      healthy ? Response.json(view()) : Response.json({ detail: "T3 Connect is down" }, { status: 503 }),
    );
    const { t3, notify } = setup();
    await t3.refresh();
    expect(t3.snapshot().fetchError).toBe("T3 Connect is down");
    expect(notify).toHaveBeenCalledWith("T3 Connect status unavailable: T3 Connect is down", "error");

    healthy = true;
    await t3.refresh();
    expect(t3.snapshot().fetchError).toBeNull();
    expect(notify).toHaveBeenCalledTimes(1);
  });
});

describe("T3 Connect polling", () => {
  it("polls every 20 s normally, every 3 s while a sign-in is pending, and not off the route", async () => {
    let body = view();
    const calls = stubFetch(() => Response.json(body));
    const { t3, route } = setup();
    const stop = t3.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(calls).toHaveLength(1);

    await vi.advanceTimersByTimeAsync(19_999);
    expect(calls).toHaveLength(1);
    body = view({ attempt: { id: "a", status: "pending", verification_url: null, user_code: null, expires_at: null, error: null } });
    await vi.advanceTimersByTimeAsync(1);
    expect(calls).toHaveLength(2); // the 20 s tick sees the pending attempt...
    await vi.advanceTimersByTimeAsync(3000);
    expect(calls).toHaveLength(3); // ...and the cadence drops to 3 s from then on
    await vi.advanceTimersByTimeAsync(3000);
    expect(calls).toHaveLength(4);

    route.set("/snapshots");
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(4);
    stop();
  });

  it("stops polling when stopped", async () => {
    const calls = stubFetch(() => Response.json(view()));
    const { t3 } = setup();
    const stop = t3.start();
    await vi.advanceTimersByTimeAsync(0);
    stop();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
  });
});

describe("T3 Connect account actions", () => {
  it("runs one account action at a time and applies its answer", async () => {
    const pending = deferred<Response>();
    const calls = stubFetch(() => pending.promise);
    const { t3 } = setup();
    const first = t3.startLogin();
    expect(t3.snapshot().busy).toBe(true);
    await t3.disconnect(); // refused while busy
    expect(calls.map((c) => `${c.init?.method} ${c.url}`)).toEqual(["POST /api/t3-connect/login"]);

    pending.resolve(Response.json(view({ status: "disconnect_pending" })));
    await first;
    expect(t3.snapshot()).toMatchObject({ busy: false, view: { status: "disconnect_pending" } });
  });

  it("does not apply an action's answer after the operator left the route, and keeps quiet", async () => {
    const pending = deferred<Response>();
    stubFetch(() => pending.promise);
    const { t3, route, notify } = setup();
    const action = t3.cancelLogin();
    route.set("/snapshots");
    pending.resolve(Response.json(view()));
    await action;
    expect(t3.snapshot().view.status).toBe("signed_out");
    expect(notify).not.toHaveBeenCalled();
  });

  it("supersedes an in-flight status refresh so its older answer is dropped", async () => {
    const status = deferred<Response>();
    stubFetch((url) => (url === "/api/t3-connect" ? status.promise : Response.json(view({ status: "reauth_required" }))));
    const { t3 } = setup();
    const refresh = t3.refresh();
    await t3.startLogin();
    status.resolve(Response.json(view({ status: "signed_out" })));
    await refresh;
    expect(t3.snapshot().view.status).toBe("reauth_required");
  });
});

describe("T3 Connect links", () => {
  it("keeps a link's in-flight change when an older status response lands, but applies the rest", async () => {
    const status = deferred<Response>();
    const toggle = deferred<Response>();
    stubFetch((url) => (url === "/api/t3-connect" ? status.promise : toggle.promise));
    const route = createRoute("/sandboxes");
    const notify = vi.fn();
    const t3 = createT3Connect({ route, notify }, { view: view({ links: [link("sb-1")] }) });

    const refresh = t3.refresh();
    const change = t3.setSandboxLink("sb-1", true, "alpha");
    expect(t3.snapshot().busyLinks).toEqual(["sb-1"]);

    status.resolve(Response.json(view({ links: [link("sb-1", { status: "linked", desired: true }), link("sb-2", { status: "linked" })] })));
    await refresh;
    const links = t3.snapshot().view.links;
    expect(links.find((l) => l.sandbox_id === "sb-1")?.status).toBe("unlinked");
    expect(links.find((l) => l.sandbox_id === "sb-2")?.status).toBe("linked");

    toggle.resolve(Response.json(link("sb-1", { status: "linking", desired: true })));
    await change;
    expect(t3.snapshot().busyLinks).toEqual([]);
    expect(t3.snapshot().view.links.find((l) => l.sandbox_id === "sb-1")?.status).toBe("linking");
    expect(notify).toHaveBeenCalledWith("T3 Connect link requested.", "success");
  });

  it("posts the requested state and profile, then refreshes the account status", async () => {
    const calls = stubFetch((url) =>
      url === "/api/t3-connect" ? Response.json(view()) : Response.json(link("sb-1")),
    );
    const { t3, notify } = setup();
    await t3.setSandboxLink("sb-1", false, null);
    const post = calls.find((c) => c.url === "/api/sandboxes/sb-1/t3-connect");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ enabled: false, profile: null });
    expect(notify).toHaveBeenCalledWith("T3 Connect unlink requested.", "success");
    await vi.waitFor(() => expect(calls.some((c) => c.url === "/api/t3-connect")).toBe(true));
  });

  it("surfaces a failed link as an error without leaking credentials", async () => {
    stubFetch((url) =>
      url === "/api/t3-connect"
        ? Response.json(view())
        : Response.json(link("sb-1", { status: "error", error: "access token: abc123secret rejected" })),
    );
    const { t3, notify } = setup();
    await t3.setSandboxLink("sb-1", true);
    const [message, kind] = notify.mock.calls[0];
    expect(kind).toBe("error");
    expect(message).toContain("T3 Connect error: credential rejected");
    expect(message).not.toContain("abc123secret");
  });

  it("refuses to link while disconnecting, to change two links' accounts at once, and off the route", async () => {
    const calls = stubFetch(() => Response.json(link("sb-1")));
    const disconnecting = createT3Connect(
      { route: createRoute("/sandboxes"), notify: vi.fn() },
      { view: view({ status: "disconnect_pending" }) },
    );
    await disconnecting.setSandboxLink("sb-1", true);
    expect(calls).toHaveLength(0);

    const { t3, route, notify } = setup("/snapshots");
    await t3.setSandboxLink("sb-1", true);
    expect(calls).toHaveLength(0);
    expect(notify).not.toHaveBeenCalled();
    route.set("/sandboxes");
    const first = t3.setSandboxLink("sb-1", true);
    await t3.setSandboxLink("sb-1", true); // same sandbox already busy
    await first;
    expect(calls.filter((c) => c.url.endsWith("/sb-1/t3-connect"))).toHaveLength(1);
  });

  it("blocks account actions while any link change is in flight", async () => {
    const toggle = deferred<Response>();
    const calls = stubFetch((url) => (url.endsWith("/sb-1/t3-connect") ? toggle.promise : Response.json(view())));
    const { t3 } = setup();
    const change = t3.setSandboxLink("sb-1", true);
    await t3.disconnect();
    expect(calls.some((c) => c.url === "/api/t3-connect/disconnect")).toBe(false);
    toggle.resolve(Response.json(link("sb-1")));
    await change;
  });
});
