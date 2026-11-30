import {
  EMPTY_T3_CONNECT,
  requestT3Connect,
  safeT3ConnectMessage,
  t3ConnectNeedsPolling,
  t3ConnectSandboxPath,
  type T3ConnectLink,
  type T3ConnectView,
} from "@/lib/t3-connect";
import type { Notify } from "./feedback";
import type { Route } from "./route";
import { createStore, type Observable } from "./store";

/** T3 Connect is only meaningful (and only fetched) while the Sandboxes page is open. */
const ACTIVE_ROUTE = "/sandboxes";
const BUSY_POLL_MS = 3000;
const IDLE_POLL_MS = 20000;

export interface T3ConnectState {
  /** The T3 Connect Account status and each sandbox's T3 Connect Link. */
  view: T3ConnectView;
  fetchError: string | null;
  /** An account-level action (login, cancel, disconnect) is in flight. */
  busy: boolean;
  /** Sandboxes with a link change in flight. */
  busyLinks: string[];
}

/**
 * The T3 Connect Account and its per-sandbox T3 Connect Links. Owns polling (3 s while a login or
 * link is changing, 20 s otherwise, only on the Sandboxes route), the late-response guards that
 * keep an older answer from overwriting a newer one, and which actions may run at the same time.
 */
export interface T3Connect extends Observable<T3ConnectState> {
  refresh(): Promise<void>;
  startLogin(): Promise<void>;
  cancelLogin(): Promise<void>;
  disconnect(): Promise<void>;
  setSandboxLink(sandboxId: string, enabled: boolean, profile?: string | null): Promise<void>;
  /** Follow the route: fetch and poll while on the Sandboxes page. Returns a function that stops. */
  start(): () => void;
}

export function createT3Connect(
  { route, notify }: { route: Pick<Route, "path" | "subscribe">; notify: Notify },
  initial: Partial<T3ConnectState> = {},
): T3Connect {
  const store = createStore<T3ConnectState>({
    view: EMPTY_T3_CONNECT,
    fetchError: null,
    busy: false,
    busyLinks: [],
    ...initial,
  });
  const busyLinks = new Set<string>();
  const linkGenerations = new Map<string, number>();
  let actionBusy = false;
  let generation = 0;
  let controller: AbortController | null = null;
  let timer: ReturnType<typeof setInterval> | null = null;
  let active = false;

  const onActiveRoute = () => route.path() === ACTIVE_ROUTE;
  const errorMessage = (err: unknown) => (err instanceof Error ? err.message : "Request failed");

  async function refresh() {
    if (!onActiveRoute() || actionBusy) return;
    const mine = ++generation;
    controller?.abort();
    const own = new AbortController();
    controller = own;
    const linkGenerationsAtStart = new Map(linkGenerations);
    try {
      const data = await requestT3Connect<T3ConnectView>("/api/t3-connect", { signal: own.signal });
      if (mine !== generation) return;
      store.update((state) => {
        // A link changed since this request began: keep what the change put there.
        const links = data.links.map((link) => {
          const requestedAt = linkGenerationsAtStart.get(link.sandbox_id) ?? 0;
          const latest = linkGenerations.get(link.sandbox_id) ?? 0;
          if (latest === requestedAt) return link;
          return state.view.links.find((item) => item.sandbox_id === link.sandbox_id) ?? link;
        });
        return { ...state, view: { ...data, links }, fetchError: null };
      });
    } catch (err) {
      if (own.signal.aborted) return;
      const message = errorMessage(err);
      store.set({ fetchError: message });
      notify(`T3 Connect status unavailable: ${message}`, "error");
    }
  }

  async function runAccountAction(path: string, method: string) {
    if (actionBusy || busyLinks.size > 0) return;
    actionBusy = true;
    store.set({ busy: true });
    const mine = ++generation;
    controller?.abort();
    try {
      const data = await requestT3Connect<T3ConnectView>(path, { method });
      if (mine === generation && onActiveRoute()) store.set({ view: data, fetchError: null });
    } catch (err) {
      if (onActiveRoute()) notify(`T3 Connect action failed: ${errorMessage(err)}`, "error");
    } finally {
      actionBusy = false;
      store.set({ busy: false });
    }
  }

  async function setSandboxLink(sandboxId: string, enabled: boolean, profile?: string | null) {
    if (!onActiveRoute() || actionBusy || busyLinks.has(sandboxId)) return;
    if (enabled && store.snapshot().view.status === "disconnect_pending") {
      notify("T3 Connect is disconnecting. Linking is unavailable until cleanup completes.", "error");
      return;
    }
    busyLinks.add(sandboxId);
    linkGenerations.set(sandboxId, (linkGenerations.get(sandboxId) ?? 0) + 1);
    store.update((state) => ({ ...state, busyLinks: [...state.busyLinks, sandboxId] }));
    try {
      const link = await requestT3Connect<T3ConnectLink>(t3ConnectSandboxPath(sandboxId), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled, profile: profile ?? null }),
      });
      if (!onActiveRoute()) return;
      store.update((state) => ({
        ...state,
        view: {
          ...state.view,
          links: [...state.view.links.filter((item) => item.sandbox_id !== sandboxId), link],
        },
      }));
      if (link.error) {
        notify(`Sandbox is running; T3 Connect ${link.status}: ${safeT3ConnectMessage(link.error)}`, "error");
      } else {
        notify(enabled ? "T3 Connect link requested." : "T3 Connect unlink requested.", "success");
      }
      void refresh();
    } catch (err) {
      if (onActiveRoute()) notify(`Could not update T3 Connect: ${errorMessage(err)}`, "error");
    } finally {
      busyLinks.delete(sandboxId);
      store.update((state) => ({ ...state, busyLinks: state.busyLinks.filter((id) => id !== sandboxId) }));
    }
  }

  const stopPolling = () => {
    if (timer) clearInterval(timer);
    timer = null;
  };

  /** One cadence rule: restart the clock whenever the view or the busy flag changes. */
  function schedulePolling() {
    stopPolling();
    const { view, busy } = store.snapshot();
    if (!active || busy) return;
    timer = setInterval(() => void refresh(), t3ConnectNeedsPolling(view) ? BUSY_POLL_MS : IDLE_POLL_MS);
  }

  function leaveRoute() {
    ++generation;
    controller?.abort();
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    refresh,
    startLogin: () => runAccountAction("/api/t3-connect/login", "POST"),
    cancelLogin: () => runAccountAction("/api/t3-connect/login", "DELETE"),
    disconnect: () => runAccountAction("/api/t3-connect/disconnect", "POST"),
    setSandboxLink,
    start() {
      let last = store.snapshot();
      const stopStore = store.subscribe(() => {
        const next = store.snapshot();
        const changed = next.view !== last.view || next.busy !== last.busy;
        last = next;
        if (changed) schedulePolling();
      });
      const followRoute = () => {
        const now = onActiveRoute();
        if (now === active) return;
        active = now;
        if (now) void refresh();
        else leaveRoute();
        schedulePolling();
      };
      const stopRoute = route.subscribe(followRoute);
      active = false;
      followRoute();
      return () => {
        stopRoute();
        stopStore();
        stopPolling();
        if (active) leaveRoute();
        active = false;
      };
    },
  };
}
