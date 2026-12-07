import {
  EMPTY_T3_CONNECT,
  requestT3Connect,
  requestT3ConnectDevices,
  removeT3ConnectDevice,
  safeT3ConnectMessage,
  t3ConnectNeedsPolling,
  t3ConnectSandboxPath,
  type T3ConnectLink,
  type T3ConnectView,
  type T3ConnectDevice,
  type T3ConnectDevicesResponse,
} from "@/lib/t3-connect";
import type { Confirm, Notify } from "./feedback";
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
  devices: T3ConnectDevicesResponse | null;
  devicesLoading: boolean;
  devicesError: string | null;
  removingDevices: string[];
  deviceRemovalErrors: Record<string, string>;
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
  refreshDevices(): Promise<void>;
  removeDevice(device: T3ConnectDevice, options?: { skipConfirm?: boolean }): Promise<void>;
  /** Follow the route: fetch and poll while on the Sandboxes page. Returns a function that stops. */
  start(): () => void;
}

export function createT3Connect(
  {
    route,
    notify,
    confirm = async () => false,
  }: { route: Pick<Route, "path" | "subscribe">; notify: Notify; confirm?: Confirm },
  initial: Partial<T3ConnectState> = {},
): T3Connect {
  const store = createStore<T3ConnectState>({
    view: EMPTY_T3_CONNECT,
    fetchError: null,
    busy: false,
    busyLinks: [],
    devices: null,
    devicesLoading: false,
    devicesError: null,
    removingDevices: [],
    deviceRemovalErrors: {},
    ...initial,
  });
  const busyLinks = new Set<string>();
  const linkGenerations = new Map<string, number>();
  let actionBusy = false;
  let generation = 0;
  let controller: AbortController | null = null;
  let timer: ReturnType<typeof setInterval> | null = null;
  let active = false;
  let devicesGeneration = 0;
  let devicesController: AbortController | null = null;
  let confirmingRemoval = false;

  async function refreshDevices() {
    const view = store.snapshot().view;
    if (!onActiveRoute() || view.status === "signed_out" || view.status === "reauth_required") return;
    const mine = ++devicesGeneration;
    devicesController?.abort();
    const own = new AbortController();
    devicesController = own;
    store.set({ devicesLoading: true });
    try {
      const data = await requestT3ConnectDevices({ signal: own.signal });
      if (mine !== devicesGeneration || !onActiveRoute()) return;
      const deviceIds = new Set(data.devices.map((device) => device.environment_id));
      store.set({
        devices: data,
        devicesLoading: false,
        devicesError: null,
        deviceRemovalErrors: Object.fromEntries(
          Object.entries(store.snapshot().deviceRemovalErrors).filter(([id]) => deviceIds.has(id)),
        ),
      });
    } catch (error) {
      if (own.signal.aborted || mine !== devicesGeneration || !onActiveRoute()) return;
      const message = errorMessage(error);
      store.set({ devicesLoading: false, devicesError: message });
      notify(`T3 Connect devices unavailable: ${message}`, "error");
    }
  }

  async function removeDevice(device: T3ConnectDevice, options: { skipConfirm?: boolean } = {}) {
    const id = device.environment_id;
    const blocked = () =>
      !onActiveRoute() ||
      actionBusy ||
      busyLinks.size > 0 ||
      store.snapshot().removingDevices.includes(id) ||
      ["signed_out", "reauth_required"].includes(store.snapshot().view.status);
    if (blocked() || (!options.skipConfirm && confirmingRemoval)) return;
    if (!options.skipConfirm) {
      confirmingRemoval = true;
      let accepted = false;
      try {
        accepted = await confirm({
          title: "Remove from T3 Connect",
          message: `Remove ${device.name} (${id})? Its T3 Connect access and registration will be revoked; compute and files remain untouched.${
            device.source === "factory_sandbox" ? " Its sandbox Connect toggle will turn off." : ""
          }`,
          confirmLabel: "Remove from T3 Connect",
          destructive: true,
        });
      } finally {
        confirmingRemoval = false;
      }
      if (!accepted || blocked()) return;
    }
    store.update((state) => ({
      ...state,
      removingDevices: [...state.removingDevices, id],
      deviceRemovalErrors: Object.fromEntries(
        Object.entries(state.deviceRemovalErrors).filter(([key]) => key !== id),
      ),
    }));
    try {
      const res = await removeT3ConnectDevice(id);
      if (!onActiveRoute()) return;
      ++devicesGeneration;
      devicesController?.abort();
      store.update((state) => {
        const links = res.account.links.map((link) => {
          const old = state.view.links.find((item) => item.sandbox_id === link.sandbox_id);
          return busyLinks.has(link.sandbox_id) && old ? old : link;
        });
        if (res.account.status === "signed_out") {
          return {
            ...state,
            view: { ...res.account, links },
            devices: null,
            devicesLoading: false,
            devicesError: null,
            deviceRemovalErrors: {},
          };
        }
        const inventory =
          res.inventory ??
          (state.devices
            ? {
                ...state.devices,
                devices: state.devices.devices.filter(
                  (item) => item.environment_id !== res.removed_environment_id,
                ),
                capacity: {
                  ...state.devices.capacity,
                  registered_count: Math.max(0, state.devices.capacity.registered_count - 1),
                },
              }
            : null);
        return {
          ...state,
          view: { ...res.account, links },
          devices: inventory,
          devicesError: res.inventory_error ? safeT3ConnectMessage(res.inventory_error) : null,
        };
      });
      notify("T3 Connect device removed.", res.inventory_error ? "error" : "success");
    } catch (error) {
      if (!onActiveRoute()) return;
      const message = errorMessage(error);
      store.update((state) => ({
        ...state,
        deviceRemovalErrors: { ...state.deviceRemovalErrors, [id]: message },
      }));
      notify(`Could not remove T3 Connect device: ${message}`, "error");
      void refresh();
    } finally {
      store.update((state) => ({
        ...state,
        removingDevices: state.removingDevices.filter((item) => item !== id),
      }));
    }
  }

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
        const clear = data.status === "signed_out";
        if (clear) { ++devicesGeneration; devicesController?.abort(); }
        if (data.status === "reauth_required") { ++devicesGeneration; devicesController?.abort(); }
        return { ...state, view: { ...data, links }, fetchError: null,
          ...(clear ? {devices:null,devicesLoading:false,devicesError:null,removingDevices:[],deviceRemovalErrors:{}} : {}),
          ...(data.status === "reauth_required" ? {devicesLoading:false} : {}) };
      });
    } catch (err) {
      if (own.signal.aborted) return;
      const message = errorMessage(err);
      store.set({ fetchError: message });
      notify(`T3 Connect status unavailable: ${message}`, "error");
    }
  }

  async function runAccountAction(path: string, method: string) {
    if (actionBusy || busyLinks.size > 0 || store.snapshot().removingDevices.length > 0) return;
    actionBusy = true;
    store.set({ busy: true });
    const mine = ++generation;
    controller?.abort();
    try {
      const data = await requestT3Connect<T3ConnectView>(path, { method });
      if (mine === generation && onActiveRoute()) { store.set({ view: data, fetchError: null }); if(data.status === "signed_out"){++devicesGeneration;devicesController?.abort();store.set({devices:null,devicesLoading:false,devicesError:null,removingDevices:[],deviceRemovalErrors:{}});} else if(data.status === "reauth_required"){++devicesGeneration;devicesController?.abort();store.set({devicesLoading:false});} }
    } catch (err) {
      if (onActiveRoute()) notify(`T3 Connect action failed: ${errorMessage(err)}`, "error");
    } finally {
      actionBusy = false;
      store.set({ busy: false });
    }
  }

  async function setSandboxLink(sandboxId: string, enabled: boolean, profile?: string | null) {
    if (!onActiveRoute() || actionBusy || busyLinks.has(sandboxId) || store.snapshot().removingDevices.length > 0) return;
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
    ++devicesGeneration;
    devicesController?.abort();
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    refresh,
    startLogin: () => runAccountAction("/api/t3-connect/login", "POST"),
    cancelLogin: () => runAccountAction("/api/t3-connect/login", "DELETE"),
    disconnect: () => runAccountAction("/api/t3-connect/disconnect", "POST"),
    setSandboxLink,
    refreshDevices,
    removeDevice,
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
