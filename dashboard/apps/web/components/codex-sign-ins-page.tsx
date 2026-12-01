"use client";

import type { CodexLoginAttempt } from "@dashboard/types";
import { CodexSignInCard } from "@/components/codex-sign-in-card";
import { ProviderSignInsPage } from "@/components/provider-sign-ins-page";

export function CodexSignInsPage() {
  return (
    <ProviderSignInsPage<CodexLoginAttempt>
      title="Codex Sign-ins"
      subtitle="Save ChatGPT sign-ins. Sign-ins A and C serve sandboxes; Sign-in B is reserved for the Quota Refresher."
      apiBase="/api/codex-admin"
      selectId="codex-modal-profile"
      searchPrefix="codex"
      loadingLabel="Loading Codex Sign-ins…"
      unavailableLabel="Codex Sign-ins unavailable"
      guidanceText="Enable device-code login in your ChatGPT security settings or workspace permissions. Authentication happens on OpenAI’s page."
      prefixSetting="codex_pool_prefix"
      Card={CodexSignInCard}
    />
  );
}
