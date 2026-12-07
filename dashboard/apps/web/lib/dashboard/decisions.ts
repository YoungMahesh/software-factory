import type { Decision } from "@dashboard/types";
import { answerDecision, fetchDecisions } from "@/lib/decisions";
import type { Notify } from "./feedback";
import { createStore, type Observable } from "./store";

export interface DecisionsState {
  decisions: Decision[];
  loading: boolean;
  loaded: boolean;
  error: string | null;
  answeringId: string | null;
}

export interface Decisions extends Observable<DecisionsState> {
  load(silent?: boolean): Promise<void>;
  answer(
    id: string,
    payload: { decision: "approved" | "declined"; expected_sha256: string; note?: string },
  ): Promise<Decision | null>;
  upsert(decision: Decision): void;
  pendingCount(): number;
}

export function createDecisions(
  deps: { notify: Notify },
  initial: Partial<DecisionsState> = {},
): Decisions {
  const store = createStore<DecisionsState>({
    decisions: [],
    loading: false,
    loaded: false,
    error: null,
    answeringId: null,
    ...initial,
  });

  async function load(silent = false) {
    if (!silent) store.set({ loading: true, error: null });
    try {
      const decisions = await fetchDecisions();
      store.set({ decisions, loading: false, loaded: true, error: null });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      store.set({ loading: false, error: msg });
      if (!silent) deps.notify(`Failed to load decisions: ${msg}`, "error");
    }
  }

  function upsert(decision: Decision) {
    store.update((state) => {
      const remaining = state.decisions.filter((item) => item.id !== decision.id);
      const next = [decision, ...remaining];
      next.sort((a, b) => {
        if (a.state === "pending" && b.state !== "pending") return -1;
        if (a.state !== "pending" && b.state === "pending") return 1;
        return (b.answered_at || b.created_at).localeCompare(a.answered_at || a.created_at);
      });
      return { ...state, decisions: next, loaded: true };
    });
  }

  async function answer(
    id: string,
    payload: { decision: "approved" | "declined"; expected_sha256: string; note?: string },
  ): Promise<Decision | null> {
    store.set({ answeringId: id });
    try {
      const updated = await answerDecision(id, payload);
      upsert(updated);
      deps.notify(
        payload.decision === "approved" ? `Approved "${updated.title}"` : `Declined "${updated.title}"`,
        payload.decision === "approved" ? "success" : "info",
      );
      return updated;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      deps.notify(`Could not record decision: ${msg}`, "error");
      return null;
    } finally {
      store.set({ answeringId: null });
    }
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    load,
    answer,
    upsert,
    pendingCount: () => store.snapshot().decisions.filter((item) => item.state === "pending").length,
  };
}
