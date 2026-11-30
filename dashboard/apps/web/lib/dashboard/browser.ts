/** Persistent key-value storage that never throws: a blocked or full store just reads as empty. */
export interface BrowserStorage {
  get(key: string): string | null;
  set(key: string, value: string): void;
}

/**
 * Everything a dashboard module needs from the browser, behind one seam. `windowBrowser` is the
 * production adapter; tests pass a fake.
 */
export interface BrowserPort {
  storage: BrowserStorage;
  /** Leave the dashboard for another page (e.g. a T3 handoff URL). */
  navigate(url: string): void;
  /** The `?launch=` request id the page was opened with, if any. */
  pendingLaunchId(): string | null;
  /** Mirror the tracked Launch Request into the URL without adding a history entry. */
  setLaunchId(id: string | null): void;
  /** Ask the browser to warn before the page is closed while `shouldWarn()` is true. Returns a remover. */
  guardUnload(shouldWarn: () => boolean): () => void;
}

const windowStorage: BrowserStorage = {
  get(key) {
    try {
      return window.localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch {
      // Ignore storage write errors
    }
  },
};

export const windowBrowser: BrowserPort = {
  storage: windowStorage,
  navigate(url) {
    if (typeof window !== "undefined") window.location.assign(url);
  },
  pendingLaunchId() {
    if (typeof window === "undefined") return null;
    return new URLSearchParams(window.location.search).get("launch");
  },
  setLaunchId(id) {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("launch", id);
    else url.searchParams.delete("launch");
    window.history.replaceState({}, "", url.toString());
  },
  guardUnload(shouldWarn) {
    if (typeof window === "undefined") return () => undefined;
    const warn = (event: BeforeUnloadEvent) => {
      if (shouldWarn()) event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  },
};

/** Storage for server rendering and tests that need none. */
export const noStorage: BrowserStorage = { get: () => null, set: () => undefined };
