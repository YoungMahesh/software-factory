import type { ComponentType } from "react";
import type { ProviderLoginAttemptBase } from "@dashboard/types";
import { AntigravitySignInsPage } from "@/components/antigravity-sign-ins-page";
import { ClaudeSignInCard } from "@/components/claude-sign-in-card";
import { CodexSignInCard } from "@/components/codex-sign-in-card";
import { OpenCodeProviderPanel } from "@/components/opencode-provider-panel";
import type { ProviderSignInCardProps } from "@/components/provider-sign-ins-page";
import { PROVIDER_UI_DATA, type PageSignInData, type PoolSignInData, type ProviderId } from "@/lib/provider-ui";

export type { ProviderId };

/** A Provider with a Sign-in Pool: one configuration-driven page renders it (ProviderSignInsPage). */
export interface PoolSignInUi extends PoolSignInData {
  Card: ComponentType<ProviderSignInCardProps<ProviderLoginAttemptBase>>;
}

/** A Provider whose page differs in structure (Antigravity accounts, OpenCode's single saved Sign-in). */
export interface PageSignInUi extends PageSignInData {
  Page: ComponentType;
}

export type ProviderUi = PoolSignInUi | PageSignInUi;

/** Each Provider's page is a row here, so the Providers page and its tabs enumerate them. Keys match the manifest ids. */
function poolUi<TAttempt extends ProviderLoginAttemptBase>(
  data: PoolSignInData,
  Card: ComponentType<ProviderSignInCardProps<TAttempt>>,
): PoolSignInUi {
  // Every pool row has the same wire shape; TAttempt only types the attempt, so the card takes the base shape.
  return { ...data, Card: Card as ComponentType<ProviderSignInCardProps<ProviderLoginAttemptBase>> };
}

export const PROVIDER_UI: Record<ProviderId, ProviderUi> = {
  codex: poolUi(PROVIDER_UI_DATA.codex, CodexSignInCard),
  claude: poolUi(PROVIDER_UI_DATA.claude, ClaudeSignInCard),
  antigravity: { ...PROVIDER_UI_DATA.antigravity, Page: AntigravitySignInsPage },
  opencode: { ...PROVIDER_UI_DATA.opencode, Page: OpenCodeProviderPanel },
};
