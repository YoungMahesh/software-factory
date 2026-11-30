import { useMemo, useSyncExternalStore } from "react";
import type { Observable } from "@/lib/dashboard/store";

type StateOf<M> = M extends Observable<infer S> ? S : never;

/**
 * The whole React layer over a dashboard module: subscribe to its snapshot and hand the page the
 * snapshot fields together with the module's intent methods. Every module goes through this one
 * helper, so no module needs React-specific code of its own.
 */
export function useModule<M extends Observable<object>>(
  module: M,
): Omit<M, keyof Observable<object>> & StateOf<M> {
  const state = useSyncExternalStore(module.subscribe, module.snapshot, module.snapshot);
  return useMemo(() => ({ ...module, ...state }), [module, state]) as Omit<
    M,
    keyof Observable<object>
  > &
    StateOf<M>;
}
