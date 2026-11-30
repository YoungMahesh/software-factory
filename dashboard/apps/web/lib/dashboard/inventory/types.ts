import type {
  FactoryAppView,
  PrimeSandboxView,
  SandboxCost,
  SandboxSummary,
  SnapshotSummary,
} from "@dashboard/types";
import type { Confirm, Notify } from "../feedback";
import type { Route } from "../route";
import type { Store } from "../store";

/** The four lists the Factory Backend serves per Modal Profile. */
export type Slice = "apps" | "primes" | "sandboxes" | "snapshots";

export interface InventoryState {
  /** Builder Workspaces (the API still calls them Factory Apps). */
  apps: FactoryAppView[];
  appsRefreshing: boolean;
  primes: PrimeSandboxView[];
  primesRefreshing: boolean;
  /** Development Sandboxes. */
  sandboxes: SandboxSummary[];
  sandboxesRefreshing: boolean;
  /** Filesystem Snapshots. */
  snapshots: SnapshotSummary[];
  snapshotsRefreshing: boolean;
  sandboxCosts: Record<string, SandboxCost>;
  costsLoading: boolean;
  costsFetchedAt: string | null;
  /** A full reload is running and the current route's lists have not landed yet. */
  loading: boolean;
  /** The 5-second, route-scoped refresh is on. */
  autoRefresh: boolean;
}

/** What Inventory needs from the rest of the dashboard. Each is a seam with a real adapter and a fake. */
export interface InventoryDeps {
  /** The selected Modal Profile; `onSelect` fires when the operator switches. */
  profile: { current(): string; onSelect(listener: (name: string) => void): () => void };
  route: Pick<Route, "path">;
  notify: Notify;
  confirm: Confirm;
  /** Leave the dashboard, e.g. to a T3 handoff URL. */
  navigate(url: string): void;
}

/** What the internal files share. Not part of the module's interface. */
export interface Core {
  store: Store<InventoryState>;
  deps: InventoryDeps;
}
