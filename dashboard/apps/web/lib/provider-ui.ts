/** The Providers of the Provider Registry, in dashboard order (ADR 0149). */
export type ProviderId = "codex" | "claude" | "antigravity" | "opencode";

export type ProviderCapability = "quota" | "automation";

interface ProviderUiBase {
  id: ProviderId;
  /** The tab's label and the Quotas page's "Manage … sign-ins" link. */
  tabLabel: string;
  /** Host-wide Sign-ins serve every Modal Profile, so the header Modal Profile selector is hidden. */
  hostWide: boolean;
  /** Whether the Quota Refresher supports quota checks and pings for this Provider. */
  quota: boolean;
  /** Whether Automation Tasks support this Provider. */
  automation: boolean;
}

/** Non-React data for a Provider with a Sign-in Pool: one configuration-driven page renders it (ProviderSignInsPage). */
export interface PoolSignInData extends ProviderUiBase {
  kind: "pool";
  title: string;
  subtitle: string;
  apiBase: string;
  selectId: string;
  searchPrefix: string;
  loadingLabel: string;
  unavailableLabel: string;
  guidanceText: string;
  /** The Host Configuration key of this provider's Sign-in Pool prefix, edited under Advanced until a Sign-in exists. */
  prefixSetting: string;
}

/** Non-React data for a Provider whose page differs in structure (Antigravity accounts, OpenCode's single saved Sign-in). */
export interface PageSignInData extends ProviderUiBase {
  kind: "page";
}

export type ProviderUiData = PoolSignInData | PageSignInData;

/** Canonical non-React UI metadata and capabilities per Provider, in dashboard order (ADR 0148, ADR 0149). */
export const PROVIDER_UI_DATA = {
  codex: {
    kind: "pool",
    id: "codex",
    tabLabel: "Codex",
    hostWide: false,
    quota: true,
    automation: true,
    title: "Codex Sign-ins",
    subtitle: "Save ChatGPT sign-ins. Sign-ins A and C serve sandboxes; Sign-in B is reserved for the Quota Refresher.",
    apiBase: "/api/codex-admin",
    selectId: "codex-modal-profile",
    searchPrefix: "codex",
    loadingLabel: "Loading Codex Sign-ins…",
    unavailableLabel: "Codex Sign-ins unavailable",
    guidanceText: "Enable device-code login in your ChatGPT security settings or workspace permissions. Authentication happens on OpenAI’s page.",
    prefixSetting: "codex_pool_prefix",
  },
  claude: {
    kind: "pool",
    id: "claude",
    tabLabel: "Claude",
    hostWide: false,
    quota: true,
    automation: true,
    title: "Claude Sign-ins",
    subtitle: "Save Anthropic sign-ins. Sign-ins A and C serve sandboxes; Sign-in B is reserved for the Quota Refresher.",
    apiBase: "/api/claude-admin",
    selectId: "claude-modal-profile",
    searchPrefix: "claude",
    loadingLabel: "Loading Claude Sign-ins…",
    unavailableLabel: "Claude Sign-ins unavailable",
    guidanceText: "Open Anthropic’s sign-in page, authorize Claude Code, and paste the returned code#state value back here.",
    prefixSetting: "claude_pool_prefix",
  },
  antigravity: {
    kind: "page",
    id: "antigravity",
    tabLabel: "Antigravity",
    hostWide: true,
    quota: true,
    automation: true,
  },
  opencode: {
    kind: "page",
    id: "opencode",
    tabLabel: "OpenCode",
    hostWide: true,
    quota: true,
    automation: false,
  },
} as const satisfies Record<ProviderId, ProviderUiData>;

export type ProviderEntryData = (typeof PROVIDER_UI_DATA)[ProviderId];

export const PROVIDER_UI_LIST: readonly ProviderEntryData[] = Object.values(PROVIDER_UI_DATA);

export type ProviderIdFor<C extends ProviderCapability> = {
  [K in ProviderId]: (typeof PROVIDER_UI_DATA)[K][C] extends true ? K : never;
}[ProviderId];

/** Provider ids supporting the given capability, in dashboard order. */
export function providersFor<C extends ProviderCapability>(capability: C): readonly ProviderIdFor<C>[] {
  return PROVIDER_UI_LIST.filter((entry) => entry[capability]).map((entry) => entry.id) as ProviderIdFor<C>[];
}

/** Map a list of Provider ids to their display labels (`tabLabel`). */
export function providerLabelsFor<Id extends ProviderId>(ids: readonly Id[]): Record<Id, string> {
  return Object.fromEntries(ids.map((id) => [id, PROVIDER_UI_DATA[id].tabLabel])) as Record<Id, string>;
}

/** Display labels keyed by Provider id, derived from `PROVIDER_UI_DATA`. */
export const PROVIDER_LABELS: Record<ProviderId, string> = providerLabelsFor(
  PROVIDER_UI_LIST.map((entry) => entry.id),
);

/** A Provider's dashboard label, falling back safely to `id` for unknown or prototype keys. */
export function providerLabel(id: string): string {
  return Object.hasOwn(PROVIDER_LABELS, id) ? PROVIDER_LABELS[id as ProviderId] : id;
}
