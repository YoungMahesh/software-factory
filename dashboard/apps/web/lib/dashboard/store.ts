/**
 * What a dashboard module exposes to the thin React layer: an immutable snapshot that keeps its
 * identity until something changes, and a way to hear about changes. Modules add intent methods
 * on top of this and keep every mutation rule behind them.
 */
export interface Observable<S> {
  snapshot(): S;
  subscribe(listener: () => void): () => void;
}

export interface Store<S> extends Observable<S> {
  /** Merge a patch. Does nothing (and notifies nobody) when every field is already identical. */
  set(patch: Partial<S>): void;
  /** Replace the state with a function of the current one; returning the same object is a no-op. */
  update(next: (current: S) => S): void;
}

export function createStore<S extends object>(initial: S): Store<S> {
  let state = initial;
  const listeners = new Set<() => void>();

  const publish = (next: S) => {
    if (next === state) return;
    state = next;
    for (const listener of [...listeners]) listener();
  };

  return {
    snapshot: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    set(patch) {
      const keys = Object.keys(patch) as (keyof S)[];
      if (keys.every((key) => Object.is(state[key], patch[key]))) return;
      publish({ ...state, ...patch });
    },
    update(next) {
      publish(next(state));
    },
  };
}
