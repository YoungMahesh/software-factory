import { windowBrowser, type BrowserPort } from "./browser";
import { createInventory, type Inventory, type InventoryState } from "./inventory";
import { createModalProfile, type ModalProfile, type ModalProfileState } from "./modal-profile";
import { createBuilder, type Builder, type BuilderState } from "./builder";
import { createFactorySettings, type FactorySettings, type FactorySettingsState } from "./factory-settings";
import { createFeedback, type Feedback, type FeedbackState } from "./feedback";
import { createRoute, type Route } from "./route";
import { createScratchpadNotes, type ScratchpadNotes, type ScratchpadNotesState } from "./scratchpad-notes";
import { createT3Connect, type T3Connect, type T3ConnectState } from "./t3-connect";

export type { BrowserPort } from "./browser";

/**
 * The dashboard's domain modules, wired to each other. The React layer creates one of these per
 * page load, calls `start()` once mounted, and hands each module to its pages through a hook.
 */
export interface Dashboard {
  feedback: Feedback;
  route: Route;
  modalProfile: ModalProfile;
  inventory: Inventory;
  builder: Builder;
  t3Connect: T3Connect;
  factorySettings: FactorySettings;
  scratchpadNotes: ScratchpadNotes;
  /** Begin route-scoped behaviour and first-load fetching. Returns a function that stops it. */
  start(): () => void;
}

export interface DashboardOptions {
  /** The route the page was opened on. */
  path?: string;
  browser?: BrowserPort;
  /** Seed module state, for server rendering and tests. */
  initial?: {
    feedback?: Partial<FeedbackState>;
    modalProfile?: Partial<ModalProfileState>;
    inventory?: Partial<InventoryState>;
    builder?: Partial<BuilderState>;
    t3Connect?: Partial<T3ConnectState>;
    factorySettings?: Partial<FactorySettingsState>;
    scratchpadNotes?: Partial<ScratchpadNotesState>;
  };
}

export function createDashboard({
  path = "/",
  browser = windowBrowser,
  initial = {},
}: DashboardOptions = {}): Dashboard {
  const feedback = createFeedback(initial.feedback);
  const route = createRoute(path);
  const modalProfile = createModalProfile({ storage: browser.storage }, initial.modalProfile);
  const inventory = createInventory(
    {
      profile: modalProfile,
      route,
      notify: feedback.notify,
      confirm: feedback.confirm,
      navigate: browser.navigate,
    },
    initial.inventory,
  );
  const t3Connect = createT3Connect({ route, notify: feedback.notify }, initial.t3Connect);
  const factorySettings = createFactorySettings({ notify: feedback.notify }, initial.factorySettings);
  const builder = createBuilder(
    {
      inventory,
      profile: modalProfile,
      defaultRepository: factorySettings,
      notify: feedback.notify,
      browser,
    },
    initial.builder,
  );
  const scratchpadNotes = createScratchpadNotes(
    { notify: feedback.notify, confirm: feedback.confirm },
    initial.scratchpadNotes,
  );

  return {
    feedback,
    route,
    modalProfile,
    inventory,
    builder,
    t3Connect,
    factorySettings,
    scratchpadNotes,
    start() {
      const stopInventory = inventory.start();
      const stopBuilder = builder.start();
      const stopT3Connect = t3Connect.start();
      return () => {
        stopInventory();
        stopBuilder();
        stopT3Connect();
      };
    },
  };
}

export { windowBrowser };
