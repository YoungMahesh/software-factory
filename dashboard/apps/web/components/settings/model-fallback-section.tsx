"use client";
import { useEffect, useState } from "react";
import type { FallbackPolicy } from "@dashboard/types";
import { useInventory, useModelFallback } from "@/hooks/use-dashboard";
import { SettingsSection } from "./section-nav";
import { modelChoices, SequenceEditor } from "@/components/model-fallback/sequence-editor";

export function ModelFallbackSection() {
  const fallback = useModelFallback();
  const { loadPolicy } = fallback;
  const { sandboxes } = useInventory();
  const [draft, setDraft] = useState<FallbackPolicy | null>(null);
  const [sandbox, setSandbox] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { void loadPolicy(); }, [loadPolicy]);
  const value = draft ?? fallback.policy;
  const providers = fallback.discovery?.sandbox_id === sandbox ? fallback.discovery.providers : [];
  const choices = modelChoices(providers);
  return <SettingsSection id="settings-model-fallback" title="Model Fallback"
    description="Continue enrolled coding conversations after a confirmed quota limit. Each conversation keeps its saved sequence until you explicitly update it.">
    <div className="rounded-2xl bg-surface-soft border border-hairline p-4 space-y-4">
      {fallback.error && <p role="alert" className="text-error text-sm">{fallback.error}</p>}
      {!value ? <p className="text-sm text-muted">Loading fallback settings…</p> : <>
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={value.enabled} onChange={e => { setDraft({ ...value, enabled: e.target.checked }); setSaved(false); }} />Enable Factory defaults for new enrollments</label>
        <label className="flex flex-wrap gap-2 items-center text-sm">Load model choices from sandbox
          <select className="rounded-lg border border-hairline bg-canvas px-2 py-2 max-w-full" value={sandbox} onChange={e => {
            setSandbox(e.target.value);
            if (e.target.value) void fallback.discover(e.target.value);
          }}><option value="">Select a running T3 sandbox</option>{sandboxes.filter(s => s.features?.t3 && !s.booting).map(s => <option key={s.id} value={s.id}>{s.name || s.id}</option>)}</select>
        </label>
        {value.rules.map((rule, index) => <div key={index} className="rounded-xl border border-hairline p-3 space-y-3">
          <div className="flex flex-wrap gap-2 items-center">
            <span className="text-xs text-muted">Starting model</span>
            <select className="rounded-lg border border-hairline bg-canvas px-2 py-2 text-sm max-w-full" value={JSON.stringify([rule.provider, rule.model])} aria-label={`Starting model ${index + 1}`}
              onChange={e => { const [provider, model] = JSON.parse(e.target.value); setDraft({ ...value, rules: value.rules.map((r, i) => i === index ? { ...r, provider, model } : r) }); setSaved(false); }}>
              <option value={JSON.stringify([rule.provider, rule.model])}>{rule.provider} · {rule.model}</option>
              {choices.filter((c, i, all) => all.findIndex(x => x.provider.provider === c.provider.provider && x.model.slug === c.model.slug) === i).map(c =>
                <option key={c.value} value={JSON.stringify([c.provider.provider, c.model.slug])}>{c.provider.provider} · {c.model.name}</option>)}
            </select>
            <button type="button" className="text-sm text-error" onClick={() => { setDraft({ ...value, rules: value.rules.filter((_, i) => i !== index) }); setSaved(false); }}>Remove rule</button>
          </div>
          <SequenceEditor providers={providers} value={rule.sequence} onChange={sequence => { setDraft({ ...value, rules: value.rules.map((r, i) => i === index ? { ...r, sequence } : r) }); setSaved(false); }} />
        </div>)}
        <div className="flex flex-wrap gap-3 items-center">
          <button type="button" className="text-primary text-sm disabled:opacity-40" disabled={!choices.length} onClick={() => {
            const c = choices.find(c => !value.rules.some(r => r.provider === c.provider.provider && r.model === c.model.slug));
            if (c) setDraft({ ...value, rules: [...value.rules, { provider: c.provider.provider, model: c.model.slug, sequence: [] }] });
            setSaved(false);
          }}>+ Add starting-model rule</button>
          <button type="button" disabled={fallback.busy || value.rules.some(r => !r.sequence.length)} className="rounded-lg bg-primary text-on-primary px-4 py-2 text-sm disabled:opacity-40" onClick={async () => {
            const result = await fallback.savePolicy(value);
            if (result) { setDraft(null); setSaved(true); }
          }}>Save fallback settings</button>
          {saved && <span role="status" className="text-sm text-muted">Saved. Existing enrollments keep their saved sequence.</span>}
        </div>
        {!sandbox && <p className="text-xs text-muted">Select a running sandbox to add model and sign-in choices. Rules can be saved for use by future sandboxes.</p>}
      </>}
    </div>
  </SettingsSection>;
}
