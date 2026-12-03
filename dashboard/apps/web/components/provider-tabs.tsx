"use client";

import { Suspense, type ComponentType, type ReactNode } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { AntigravitySignInsPage } from "@/components/antigravity-sign-ins-page";
import { ClaudeSignInsPage } from "@/components/claude-sign-ins-page";
import { CodexSignInsPage } from "@/components/codex-sign-ins-page";
import { OpenCodeSignInPage } from "@/components/opencode-sign-in-page";
import { HostSignInsPage } from "@/components/host-sign-ins-page";

export const PROVIDERS_PATH = "/providers";

export interface ProviderTab {
  /** Value of the `?provider=` query parameter that selects this tab. */
  id: string;
  label: string;
  /** Host-wide Sign-ins serve every Modal Profile, so the header Modal Profile selector is hidden. */
  hostWide: boolean;
  /** The tab's body. Only the selected tab is mounted, so only it loads and polls. */
  Panel: ComponentType;
}

/** The tab registry: adding a provider to the Providers page is one entry here. The first entry is the default. */
export const PROVIDER_TABS: readonly ProviderTab[] = [
  { id: "codex", label: "Codex", hostWide: false, Panel: CodexSignInsPage },
  { id: "claude", label: "Claude", hostWide: false, Panel: ClaudeSignInsPage },
  { id: "antigravity", label: "Antigravity", hostWide: true, Panel: AntigravitySignInsPage },
  { id: "opencode", label: "OpenCode", hostWide: true, Panel: OpenCodeSignInPage },
  { id: "host", label: "Factory Host", hostWide: true, Panel: HostSignInsPage },
];

/** A missing or unknown value selects the default (first) tab. */
export function resolveProviderTab(value: string | null | undefined): ProviderTab {
  return PROVIDER_TABS.find((tab) => tab.id === value) ?? PROVIDER_TABS[0];
}

export function providerTabHref(id: string): string {
  return `${PROVIDERS_PATH}?provider=${encodeURIComponent(id)}`;
}

export function useActiveProviderTab(): ProviderTab {
  return resolveProviderTab(useSearchParams().get("provider"));
}

function HideOnHostWideProviders({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const tab = useActiveProviderTab();
  return pathname === PROVIDERS_PATH && tab.hostWide ? null : <>{children}</>;
}

/** Renders its children wherever a Modal Profile applies: everywhere except a host-wide provider tab. */
export function ModalProfileScope({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={children}>
      <HideOnHostWideProviders>{children}</HideOnHostWideProviders>
    </Suspense>
  );
}
