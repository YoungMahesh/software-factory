import { createStaleGuard, fetchSlice, type StaleGuard } from "./guard";
import type { Costs } from "./costs";
import type { Core, InventoryState, Slice } from "./types";

export const SLICES: readonly Slice[] = ["apps", "primes", "sandboxes", "snapshots"];

/** Where each list lives, which query shape it takes, and whether its refresh also refreshes costs. */
const SPEC: Record<Slice, { path: string; query: "sandboxes" | "snapshots"; withCosts: boolean }> = {
  apps: { path: "/api/apps", query: "snapshots", withCosts: true },
  primes: { path: "/api/primes", query: "snapshots", withCosts: true },
  sandboxes: { path: "/api/sandboxes", query: "sandboxes", withCosts: false },
  snapshots: { path: "/api/snapshots", query: "snapshots", withCosts: false },
};

export interface Slices {
  guard: StaleGuard;
  /** The list URL for a profile (default: the selected one). */
  url(slice: Slice, profile?: string): string;
  profileOf(profile?: string): string;
  /** Fetch one list and apply it unless the guard moved on since `startedUnder`. */
  fetch(slice: Slice, url: string, startedUnder?: number): Promise<void>;
  /** Refresh one list (and costs, where today's behaviour does). Skipped while that list is in flight. */
  refresh(slice: Slice): Promise<void>;
}

export function createSlices({ store, deps }: Core, costs: Costs): Slices {
  const guard = createStaleGuard();
  const inFlight: Record<Slice, boolean> = { apps: false, primes: false, sandboxes: false, snapshots: false };
  const flag = (slice: Slice) => `${slice}Refreshing` as keyof InventoryState;

  const profileOf = (profile?: string) => profile ?? deps.profile.current();

  function url(slice: Slice, profile?: string) {
    const selected = profileOf(profile);
    const profileParam = selected ? `profile=${encodeURIComponent(selected)}` : "";
    const { path, query } = SPEC[slice];
    if (query === "sandboxes") {
      return `${path}?${["all_apps=true", ...(profileParam ? [profileParam] : [])].join("&")}`;
    }
    return `${path}${profileParam ? `?${profileParam}` : ""}`;
  }

  const apply = (slice: Slice) => (data: unknown) => store.set({ [slice]: data } as Partial<InventoryState>);

  const fetchOne = (slice: Slice, listUrl: string, startedUnder?: number) =>
    fetchSlice(listUrl, apply(slice), guard, startedUnder);

  async function refresh(slice: Slice) {
    if (inFlight[slice]) return;
    inFlight[slice] = true;
    store.set({ [flag(slice)]: true } as Partial<InventoryState>);
    try {
      const selected = profileOf();
      await Promise.all([
        fetchOne(slice, url(slice, selected)),
        SPEC[slice].withCosts ? costs.fetch({ profile: selected, force: false }) : undefined,
      ]);
    } finally {
      inFlight[slice] = false;
      store.set({ [flag(slice)]: false } as Partial<InventoryState>);
    }
  }

  return { guard, url, profileOf, fetch: fetchOne, refresh };
}
