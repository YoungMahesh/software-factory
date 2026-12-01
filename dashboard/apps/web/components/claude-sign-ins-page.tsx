"use client";

import type { ClaudeLoginAttempt } from "@dashboard/types";
import { ClaudeSignInCard } from "@/components/claude-sign-in-card";
import { ProviderSignInsPage } from "@/components/provider-sign-ins-page";

export function ClaudeSignInsPage() {
  return (
    <ProviderSignInsPage<ClaudeLoginAttempt>
      title="Claude Sign-ins"
      subtitle="Save Anthropic sign-ins. Sign-ins A and C serve sandboxes; Sign-in B is reserved for the Quota Refresher."
      apiBase="/api/claude-admin"
      selectId="claude-modal-profile"
      searchPrefix="claude"
      loadingLabel="Loading Claude Sign-ins…"
      unavailableLabel="Claude Sign-ins unavailable"
      guidanceText="Open Anthropic’s sign-in page, authorize Claude Code, and paste the returned code#state value back here."
      prefixSetting="claude_pool_prefix"
      Card={ClaudeSignInCard}
    />
  );
}
