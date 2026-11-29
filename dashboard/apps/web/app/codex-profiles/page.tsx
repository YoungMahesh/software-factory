"use client";

import type { CodexLoginAttempt } from "@dashboard/types";
import { CodexProfileCard } from "@/components/codex-profile-card";
import { ProviderProfilesPage } from "@/components/provider-profiles-page";

export default function CodexProfilesPage() {
  return (
    <ProviderProfilesPage<CodexLoginAttempt>
      title="Codex Profiles"
      subtitle="Save ChatGPT sign-ins for sandbox profiles A/C and Quota Refresher profile B."
      apiBase="/api/codex-admin"
      selectId="codex-modal-profile"
      searchPrefix="codex"
      loadingLabel="Loading Codex Profiles…"
      unavailableLabel="Codex profiles unavailable"
      guidanceText="Enable device-code login in your ChatGPT security settings or workspace permissions. Authentication happens on OpenAI’s page."
      Card={CodexProfileCard}
    />
  );
}
