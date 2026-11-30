import { windowBrowser, type BrowserPort } from "./browser";
import { createFeedback, type Feedback, type FeedbackState } from "./feedback";
import { createRoute, type Route } from "./route";
import { createT3Connect, type T3Connect, type T3ConnectState } from "./t3-connect";

export type { BrowserPort } from "./browser";

/**
 * The dashboard's domain modules, wired to each other. The React layer creates one of these per
 * page load, calls `start()` once mounted, and hands each module to its pages through a hook.
 */
export interface Dashboard {
  feedback: Feedback;
  route: Route;
  t3Connect: T3Connect;
  /** Begin route-scoped behaviour and first-load fetching. Returns a function that stops it. */
  start(): () => void;
}

export interface DashboardOptions {
  /** The route the page was opened on. */
  path?: string;
  browser?: BrowserPort;
  /** Seed module state, for server rendering and tests. */
  initial?: { feedback?: Partial<FeedbackState>; t3Connect?: Partial<T3ConnectState> };
}

export function createDashboard({
  path = "/",
  initial = {},
}: DashboardOptions = {}): Dashboard {
  const feedback = createFeedback(initial.feedback);
  const route = createRoute(path);
  const t3Connect = createT3Connect({ route, notify: feedback.notify }, initial.t3Connect);

  return {
    feedback,
    route,
    t3Connect,
    start() {
      const stopT3Connect = t3Connect.start();
      return () => {
        stopT3Connect();
      };
    },
  };
}

export { windowBrowser };
