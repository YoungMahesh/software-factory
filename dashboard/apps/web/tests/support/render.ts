import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { DashboardContext } from "@/hooks/use-dashboard";
import { createDashboard, type Dashboard } from "@/lib/dashboard";

/**
 * Server-render an element inside real dashboard modules (seed them through `createDashboard`).
 * Effects do not run, so this mounts the thin hook wiring and shows what the seeded state renders.
 */
export function renderWithDashboard(
  element: ReactElement,
  dashboard: Dashboard = createDashboard(),
): string {
  return renderToStaticMarkup(
    createElement(DashboardContext.Provider, { value: dashboard }, element),
  );
}

export function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((done, fail) => {
    resolve = done;
    reject = fail;
  });
  return { promise, resolve, reject };
}
