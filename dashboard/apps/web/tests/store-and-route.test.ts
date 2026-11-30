import { describe, expect, it, vi } from "vitest";
import { createRoute } from "@/lib/dashboard/route";
import { createStore } from "@/lib/dashboard/store";

describe("module store", () => {
  it("keeps the snapshot identity until something changes", () => {
    const store = createStore({ count: 0, label: "a" });
    const first = store.snapshot();
    const listener = vi.fn();
    store.subscribe(listener);

    store.set({ count: 0 });
    expect(store.snapshot()).toBe(first);
    expect(listener).not.toHaveBeenCalled();

    store.set({ count: 1 });
    expect(store.snapshot()).toEqual({ count: 1, label: "a" });
    expect(store.snapshot()).not.toBe(first);
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("supports functional updates and no-op returns", () => {
    const store = createStore({ items: ["a"] });
    const listener = vi.fn();
    store.subscribe(listener);
    store.update((s) => s);
    expect(listener).not.toHaveBeenCalled();
    store.update((s) => ({ items: [...s.items, "b"] }));
    expect(store.snapshot().items).toEqual(["a", "b"]);
    expect(listener).toHaveBeenCalledTimes(1);
  });
});

describe("route", () => {
  it("starts on the given path, normalises empty paths and notifies only on a real change", () => {
    const route = createRoute("/sandboxes");
    const listener = vi.fn();
    route.subscribe(listener);
    expect(route.path()).toBe("/sandboxes");
    route.set("/sandboxes");
    expect(listener).not.toHaveBeenCalled();
    route.set("/snapshots");
    expect(route.path()).toBe("/snapshots");
    route.set(null);
    expect(route.path()).toBe("/");
    expect(listener).toHaveBeenCalledTimes(2);
  });
});
