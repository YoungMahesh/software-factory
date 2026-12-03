"use client";
import type { FallbackPolicy, FallbackProvider, FallbackRequest } from "@dashboard/types";
import { SequenceEditor } from "./sequence-editor";

export function EnrollmentControl({ value, onChange, policy, providers, provider, model }: {
  value: FallbackRequest; onChange: (value: FallbackRequest) => void; policy: FallbackPolicy | null;
  providers: FallbackProvider[]; provider: string; model: string;
}) {
  const sequence = value.mode === "custom" ? value.sequence : value.mode === "default" && policy?.enabled
    ? policy.rules.find(rule => rule.provider === provider && rule.model === model)?.sequence ?? [] : [];
  return <div className="space-y-2 text-sm">
    <label className="flex flex-wrap items-center gap-2">Automatic fallback
      <select aria-label="Automatic fallback" className="rounded-lg border border-hairline bg-canvas px-2 py-2 text-ink"
        value={value.mode} onChange={e => onChange({ mode: e.target.value as FallbackRequest["mode"], sequence: e.target.value === "custom" ? sequence : [] })}>
        <option value="default">Use Factory default</option><option value="off">Off</option><option value="custom">Custom</option>
      </select>
    </label>
    {value.mode === "custom" && <SequenceEditor value={value.sequence} providers={providers} onChange={sequence => onChange({ mode: "custom", sequence })} />}
    <p className="text-xs text-muted break-words">{model}{sequence.map(c => ` → ${c.instance_id} · ${c.model}`).join("")}
      {!sequence.length && value.mode !== "off" ? " · No fallback configured" : ""}</p>
    {sequence.some(c => !providers.some(p => p.instance_id === c.instance_id && p.ready && p.models.some(m => m.slug === c.model))) &&
      <p className="text-xs text-muted">Some choices are unavailable in this sandbox and will be skipped.</p>}
    {!!sequence.length && <p className="text-xs text-muted">If all choices are exhausted, wait for a known quota reset.</p>}
  </div>;
}
