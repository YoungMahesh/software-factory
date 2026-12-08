import type { ComponentType } from "react";
import type { ProviderLoginAttemptBase } from "@dashboard/types";
import { AntigravitySignInsPage } from "@/components/antigravity-sign-ins-page";
import { ClaudeSignInCard } from "@/components/claude-sign-in-card";
import { CodexSignInCard } from "@/components/codex-sign-in-card";
import { OpenCodeSignInPage } from "@/components/opencode-sign-in-page";
import type { ProviderSignInCardProps } from "@/components/provider-sign-ins-page";

/** The Providers of the Provider Registry, in dashboard order (ADR 0149). */
export type ProviderId = "codex" | "claude" | "antigravity" | "opencode";

interface ProviderTabUi {
  id: ProviderId;
  /** The tab's label and the Quotas page's "Manage … sign-ins" link. */
  tabLabel: string;
  /** Host-wide Sign-ins serve every Modal Profile, so the header Modal Profile selector is hidden. */
  hostWide: boolean;
}

/** A Provider with a Sign-in Pool: one configuration-driven page renders it (ProviderSignInsPage). */
export interface PoolSignInUi extends ProviderTabUi {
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
  Card: ComponentType<ProviderSignInCardProps<ProviderLoginAttemptBase>>;
}

/** A Provider whose page differs in structure (Antigravity accounts, OpenCode's single saved Sign-in). */
export interface PageSignInUi extends ProviderTabUi {
  kind: "page";
  Page: ComponentType;
}

export type ProviderUi = PoolSignInUi | PageSignInUi;

/** Each Provider's page is a row here, so the Settings Providers section and its tabs enumerate them. Keys match the manifest ids. */
function poolUi<TAttempt extends ProviderLoginAttemptBase>(
  ui: Omit<PoolSignInUi, "kind" | "Card"> & { Card: ComponentType<ProviderSignInCardProps<TAttempt>> },
): PoolSignInUi {
  // Every pool row has the same wire shape; TAttempt only types the attempt, so the card takes the base shape.
  return { kind: "pool", ...ui, Card: ui.Card as ComponentType<ProviderSignInCardProps<ProviderLoginAttemptBase>> };
}

export const PROVIDER_UI: Record<ProviderId, ProviderUi> = {
  codex: poolUi({
    id: "codex",
    tabLabel: "Codex",
    hostWide: false,
    title: "Codex Sign-ins",
    subtitle: "Save ChatGPT sign-ins. Sign-ins A and C serve sandboxes; Sign-in B is reserved for the Quota Refresher.",
    apiBase: "/api/codex-admin",
    selectId: "codex-modal-profile",
    searchPrefix: "codex",
    loadingLabel: "Loading Codex Sign-ins…",
    unavailableLabel: "Codex Sign-ins unavailable",
    guidanceText: "Enable device-code login in your ChatGPT security settings or workspace permissions. Authentication happens on OpenAI’s page.",
    prefixSetting: "codex_pool_prefix",
    Card: CodexSignInCard,
  }),
  claude: poolUi({
    id: "claude",
    tabLabel: "Claude",
    hostWide: false,
    title: "Claude Sign-ins",
    subtitle: "Save Anthropic sign-ins. Sign-ins A and C serve sandboxes; Sign-in B is reserved for the Quota Refresher.",
    apiBase: "/api/claude-admin",
    selectId: "claude-modal-profile",
    searchPrefix: "claude",
    loadingLabel: "Loading Claude Sign-ins…",
    unavailableLabel: "Claude Sign-ins unavailable",
    guidanceText: "Open Anthropic’s sign-in page, authorize Claude Code, and paste the returned code#state value back here.",
    prefixSetting: "claude_pool_prefix",
    Card: ClaudeSignInCard,
  }),
  antigravity: { kind: "page", id: "antigravity", tabLabel: "Antigravity", hostWide: true, Page: AntigravitySignInsPage },
  opencode: { kind: "page", id: "opencode", tabLabel: "OpenCode", hostWide: true, Page: OpenCodeSignInPage },
};
