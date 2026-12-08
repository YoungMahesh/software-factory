"use client";

import { Suspense, type ComponentType, type ReactNode } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { HostSignInsPage } from "@/components/host-sign-ins-page";
import { ProviderSignInsPage } from "@/components/provider-sign-ins-page";
import { DeviceSignInsSection } from "@/components/device-sign-ins-section";
import { useProviderManifest } from "@/hooks/use-provider-manifest";
import { PROVIDER_UI, type ProviderUi } from "@/components/provider-ui";
import { isProvidersSection } from "@/lib/provider-links";

export { providerTabHref } from "@/lib/provider-links";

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
  if (ui.kind !== "pool") return ui.Page;
  if (ui.id === "codex") return function CodexProviderPanel() {
    const manifest = useProviderManifest();
    const capability = manifest?.find((entry) => entry.id === "codex")?.device_signin;
    return <div className="space-y-6"><ProviderSignInsPage ui={ui} />{capability !== false && <DeviceSignInsSection />}</div>;
  };
  return function PoolProviderPanel() {
    return <ProviderSignInsPage ui={ui} />;
  };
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

export function useActiveProviderTab(): ProviderTab {
  return resolveProviderTab(useSearchParams().get("provider"));
}

function HideOnHostWideProviders({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const section = useSearchParams().get("section");
  const tab = useActiveProviderTab();
  return isProvidersSection(pathname, section) && tab.hostWide ? null : <>{children}</>;
}

/** Renders its children wherever a Modal Profile applies: everywhere except a host-wide provider tab. */
export function ModalProfileScope({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={children}>
      <HideOnHostWideProviders>{children}</HideOnHostWideProviders>
    </Suspense>
  );
}
