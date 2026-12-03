"use client";

import { Suspense, type ComponentType, type ReactNode } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { HostSignInsPage } from "@/components/host-sign-ins-page";
import { ProviderSignInsPage } from "@/components/provider-sign-ins-page";
import { PROVIDER_UI, type ProviderUi } from "@/components/provider-ui";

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

/** A Provider's tab body: a Sign-in Pool page configured by its row, or the row's own page. */
function panelFor(ui: ProviderUi): ComponentType {
  return ui.kind === "pool" ? () => <ProviderSignInsPage ui={ui} /> : ui.Page;
}

/** The tab registry: one tab per Provider in PROVIDER_UI, then the Factory Host. The first entry is the default. */
export const PROVIDER_TABS: readonly ProviderTab[] = [
  ...Object.values(PROVIDER_UI).map((ui) => ({ id: ui.id, label: ui.tabLabel, hostWide: ui.hostWide, Panel: panelFor(ui) })),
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
