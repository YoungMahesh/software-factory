import type { SandboxCostsResponse } from "@dashboard/types";
import type { Core } from "./types";

/** How long a successful cost fetch satisfies the poll and silent reloads. */
const COST_POLL_INTERVAL_MS = 60_000;

export interface Costs {
  /** Fetch costs for a profile (default: the selected one). Only the latest request's answer applies. */
  fetch(options?: { profile?: string; force?: boolean }): Promise<void>;
  /** The poll and silent reloads only fetch costs when this is true; explicit refreshes always do. */
  isDue(): boolean;
}

export function createCosts({ store, deps }: Core): Costs {
  let lastFetchedAt = 0;
  let requestSeq = 0;

  async function fetchCosts({ profile, force = false }: { profile?: string; force?: boolean } = {}) {
    const selected = profile ?? deps.profile.current();
    const seq = ++requestSeq;
    store.set({ costsLoading: true });
    try {
      const params = new URLSearchParams({ all_apps: "true" });
      if (selected) params.set("profile", selected);
      if (force) params.set("refresh", "true");
      const res = await fetch(`/api/sandboxes/costs?${params.toString()}`, { cache: "no-store" });
      if (!res.ok || seq !== requestSeq) return;
      const data = (await res.json()) as SandboxCostsResponse;
      if (seq !== requestSeq) return;
      store.set({ sandboxCosts: data.costs ?? {}, costsFetchedAt: data.fetched_at ?? null });
      lastFetchedAt = Date.now();
    } catch (err) {
      console.error("Failed refreshing sandbox costs:", err);
    } finally {
      if (seq === requestSeq) store.set({ costsLoading: false });
    }
  }

  return {
    fetch: fetchCosts,
    isDue: () => Date.now() - lastFetchedAt >= COST_POLL_INTERVAL_MS,
  };
}
