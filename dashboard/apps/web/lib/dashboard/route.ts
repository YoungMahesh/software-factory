/**
 * The active dashboard route, as an input that domain modules read lazily (route-scoped refresh)
 * or subscribe to (route-scoped activation). The React layer keeps it in sync with the router.
 */
export interface Route {
  path(): string;
  set(path: string | null | undefined): void;
  subscribe(listener: () => void): () => void;
}

export function createRoute(initial = "/"): Route {
  let current = initial || "/";
  const listeners = new Set<() => void>();
  return {
    path: () => current,
    set(path) {
      const next = path || "/";
      if (next === current) return;
      current = next;
      for (const listener of [...listeners]) listener();
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}
