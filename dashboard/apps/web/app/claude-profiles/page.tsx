"use client";

import type { ClaudeLoginAttempt } from "@dashboard/types";
import { ClaudeProfileCard } from "@/components/claude-profile-card";
import { ProviderProfilesPage } from "@/components/provider-profiles-page";

export default function ClaudeProfilesPage() {
  return (
    <ProviderProfilesPage<ClaudeLoginAttempt>
      title="Claude Profiles"
      subtitle="Save Anthropic sign-ins for sandbox profiles A/C and Quota Refresher profile B."
      apiBase="/api/claude-admin"
      selectId="claude-modal-profile"
      searchPrefix="claude"
      loadingLabel="Loading Claude Profiles…"
      unavailableLabel="Claude profiles unavailable"
      guidanceText="Open Anthropic’s sign-in page, authorize Claude Code, and paste the returned code#state value back here."
      Card={ClaudeProfileCard}
    />
  );
}
