"use client";

import { useRouter } from "next/navigation";
import { PROVIDER_PANEL_ID, ProviderTabList, providerTabDomId } from "@/components/provider-tab-list";
import { providerTabHref, useActiveProviderTab } from "@/components/provider-tabs";

export function ProvidersPage() {
  const router = useRouter();
  const active = useActiveProviderTab();
  const Panel = active.Panel;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold">Providers</h1>
        <p className="text-sm text-muted mt-1">
          Manage the saved sign-ins that sandboxes and the Quota Refresher use for each provider.
        </p>
      </div>
      <ProviderTabList
        activeId={active.id}
        onSelect={(id) => {
          if (id !== active.id) router.replace(providerTabHref(id), { scroll: false });
        }}
      />
      <div role="tabpanel" id={PROVIDER_PANEL_ID} aria-labelledby={providerTabDomId(active.id)}>
        <Panel key={active.id} />
      </div>
    </div>
  );
}
