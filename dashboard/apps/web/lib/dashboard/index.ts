import { windowBrowser, type BrowserPort } from "./browser";
import { createFeedback, type Feedback, type FeedbackState } from "./feedback";
import { createRoute, type Route } from "./route";

export type { BrowserPort } from "./browser";

/**
 * The dashboard's domain modules, wired to each other. The React layer creates one of these per
 * page load, calls `start()` once mounted, and hands each module to its pages through a hook.
 */
export interface Dashboard {
  feedback: Feedback;
  route: Route;
  /** Begin route-scoped behaviour and first-load fetching. Returns a function that stops it. */
  start(): () => void;
}

export interface DashboardOptions {
  /** The route the page was opened on. */
  path?: string;
  browser?: BrowserPort;
  /** Seed module state, for server rendering and tests. */
  initial?: { feedback?: Partial<FeedbackState> };
}

export function createDashboard({
  path = "/",
  initial = {},
}: DashboardOptions = {}): Dashboard {
  const feedback = createFeedback(initial.feedback);
  const route = createRoute(path);

  return {
    feedback,
    route,
    start() {
      return () => undefined;
    },
  };
}

export { windowBrowser };
