import type { KeyboardEvent } from "react";
import { PROVIDER_TABS } from "@/components/provider-tabs";

export const PROVIDER_PANEL_ID = "provider-tabpanel";
export const providerTabDomId = (id: string) => `provider-tab-${id}`;

/** The tab an arrow, Home, or End key moves to from `activeId`, wrapping at both ends; null for any other key. */
export function nextProviderTabId(activeId: string, key: string): string | null {
  const index = PROVIDER_TABS.findIndex((tab) => tab.id === activeId);
  const target: Record<string, number> = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: PROVIDER_TABS.length - 1 };
  if (!(key in target)) return null;
  return PROVIDER_TABS[(target[key] + PROVIDER_TABS.length) % PROVIDER_TABS.length].id;
}

/** An accessible tablist over the registry: roving tabindex, arrow-key selection. */
export function ProviderTabList({ activeId, onSelect }: { activeId: string; onSelect: (id: string) => void }) {
  function moveSelection(event: KeyboardEvent<HTMLElement>) {
    const next = nextProviderTabId(activeId, event.key);
    if (!next) return;
    event.preventDefault();
    onSelect(next);
    event.currentTarget.querySelector<HTMLElement>(`#${providerTabDomId(next)}`)?.focus();
  }

  return (
    <div
      role="tablist"
      aria-label="Providers"
      onKeyDown={moveSelection}
      className="flex flex-wrap gap-1.5 rounded-xl border border-hairline bg-surface-soft p-1 w-full sm:w-fit"
    >
      {PROVIDER_TABS.map((tab) => {
        const selected = tab.id === activeId;
        return (
          <button
            key={tab.id}
            id={providerTabDomId(tab.id)}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={PROVIDER_PANEL_ID}
            tabIndex={selected ? 0 : -1}
            onClick={() => onSelect(tab.id)}
            className={`flex-1 sm:flex-none px-3.5 py-2 rounded-lg text-sm font-medium transition-colors ${
              selected ? "bg-primary text-on-primary shadow-xs" : "text-muted hover:text-ink hover:bg-surface-card/60"
            }`}
          >
            {tab.label}
          </button>
        );
      })}
    </div>
  );
}
