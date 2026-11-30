import { afterEach, describe, expect, it, vi } from "vitest";
import type { BrowserStorage } from "@/lib/dashboard/browser";
import { createModalProfile, MODAL_PROFILE_STORAGE_KEY } from "@/lib/dashboard/modal-profile";

const profiles = [
  { name: "alpha", active: false },
  { name: "beta", active: true },
];

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  const storage: BrowserStorage = { get: (k) => data.get(k) ?? null, set: (k, v) => void data.set(k, v) };
  return { storage, data };
}

afterEach(() => vi.unstubAllGlobals());

describe("Modal Profile selection", () => {
  it("restores the remembered profile before loading the list, and keeps it when it still exists", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json(profiles)));
    const { storage } = memoryStorage({ [MODAL_PROFILE_STORAGE_KEY]: " beta " });
    const profile = createModalProfile({ storage });
    const loading = profile.load();
    expect(profile.current()).toBe("beta");
    expect(profile.snapshot().loaded).toBe(false);
    await loading;
    expect(profile.snapshot()).toMatchObject({ selected: "beta", loaded: true, profiles });
  });

  it("falls back to all, and forgets the remembered name, when that profile no longer exists", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json(profiles)));
    const { storage, data } = memoryStorage({ [MODAL_PROFILE_STORAGE_KEY]: "retired" });
    const profile = createModalProfile({ storage });
    await profile.load();
    expect(profile.current()).toBe("all");
    expect(data.get(MODAL_PROFILE_STORAGE_KEY)).toBe("all");
  });

  it("keeps the remembered profile when the list is empty or cannot be loaded, and still finishes loading", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { storage } = memoryStorage({ [MODAL_PROFILE_STORAGE_KEY]: "beta" });
    vi.stubGlobal("fetch", vi.fn(async () => Response.json([])));
    const empty = createModalProfile({ storage });
    await empty.load();
    expect(empty.snapshot()).toMatchObject({ selected: "beta", loaded: true });

    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("offline"); }));
    const offline = createModalProfile({ storage });
    await offline.load();
    expect(offline.snapshot()).toMatchObject({ selected: "beta", loaded: true, profiles: [] });
  });

  it("remembers a selection and tells listeners, even when it repeats", () => {
    const { storage, data } = memoryStorage();
    const profile = createModalProfile({ storage });
    const listener = vi.fn();
    const stop = profile.onSelect(listener);
    profile.select("alpha");
    profile.select("alpha");
    expect(profile.current()).toBe("alpha");
    expect(data.get(MODAL_PROFILE_STORAGE_KEY)).toBe("alpha");
    expect(listener).toHaveBeenCalledTimes(2);
    stop();
    profile.select("beta");
    expect(listener).toHaveBeenCalledTimes(2);
  });

  it("does not announce a restored or corrected selection as a switch", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json(profiles)));
    const { storage } = memoryStorage({ [MODAL_PROFILE_STORAGE_KEY]: "retired" });
    const profile = createModalProfile({ storage });
    const listener = vi.fn();
    profile.onSelect(listener);
    await profile.load();
    expect(listener).not.toHaveBeenCalled();
  });
});
