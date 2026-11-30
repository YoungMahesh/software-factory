import type { ProfileInfo } from "@dashboard/types";
import type { BrowserStorage } from "./browser";
import { createStore, type Observable } from "./store";

export const MODAL_PROFILE_STORAGE_KEY = "sf-dashboard:modal-profile";

export interface ModalProfileState {
  /** The selected Modal Profile name, or "all". */
  selected: string;
  profiles: ProfileInfo[];
  loaded: boolean;
}

/**
 * Which Modal Profile the operator is looking at. Domain modules read `current()` when they
 * build a request and subscribe with `onSelect` to discard what belongs to the previous profile.
 */
export interface ModalProfile extends Observable<ModalProfileState> {
  current(): string;
  /** Switch profile, remember it, and tell every `onSelect` listener (even for the same name). */
  select(name: string): void;
  onSelect(listener: (name: string) => void): () => void;
  /** Restore the remembered selection, then load the profile list and drop a vanished selection. */
  load(): Promise<void>;
}

export function createModalProfile(
  { storage }: { storage: BrowserStorage },
  initial: Partial<ModalProfileState> = {},
): ModalProfile {
  const store = createStore<ModalProfileState>({
    selected: "all",
    profiles: [],
    loaded: false,
    ...initial,
  });
  const selectListeners = new Set<(name: string) => void>();

  async function load() {
    const saved = storage.get(MODAL_PROFILE_STORAGE_KEY)?.trim();
    if (saved) store.set({ selected: saved });
    try {
      const res = await fetch("/api/profiles", { cache: "no-store" });
      const profiles: ProfileInfo[] = res.ok ? await res.json() : [];
      const { selected } = store.snapshot();
      if (selected !== "all" && profiles.length > 0 && !profiles.some((p) => p.name === selected)) {
        storage.set(MODAL_PROFILE_STORAGE_KEY, "all");
        store.set({ profiles, selected: "all" });
      } else {
        store.set({ profiles });
      }
    } catch (err) {
      console.error("Failed fetching profiles:", err);
    } finally {
      store.set({ loaded: true });
    }
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    current: () => store.snapshot().selected,
    select(name) {
      store.set({ selected: name });
      storage.set(MODAL_PROFILE_STORAGE_KEY, name);
      for (const listener of [...selectListeners]) listener(name);
    },
    onSelect(listener) {
      selectListeners.add(listener);
      return () => {
        selectListeners.delete(listener);
      };
    },
    load,
  };
}
