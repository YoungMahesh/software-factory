"use client";
import type { FallbackChoice, FallbackProvider } from "@dashboard/types";

const input = "max-w-full rounded-lg border border-hairline bg-canvas px-2 py-2 text-sm text-ink";
export const modelChoices = (providers: FallbackProvider[]) => providers.flatMap(p => p.models.map(m => ({
  provider: p, model: m, value: JSON.stringify([p.instance_id, m.slug]),
})));

export function SequenceEditor({ value, providers, onChange }: {
  value: FallbackChoice[]; providers: FallbackProvider[]; onChange: (value: FallbackChoice[]) => void;
}) {
  const choices = modelChoices(providers);
  function move(index: number, direction: number) {
    const next = [...value];
    [next[index], next[index + direction]] = [next[index + direction], next[index]];
    onChange(next);
  }
  return <div className="space-y-3">
    {value.map((choice, index) => {
      const selected = choices.find(c => c.provider.instance_id === choice.instance_id && c.model.slug === choice.model);
      const unavailable = !selected || !selected.provider.enabled || !selected.provider.installed || !selected.provider.ready;
      return <div key={index} className="rounded-xl border border-hairline bg-surface-soft p-3 space-y-2">
        <div className="flex flex-wrap gap-2 items-center">
          <span className="text-xs text-muted">{index + 1}.</span>
          <select className={input} aria-label={`Fallback model ${index + 1}`}
            value={JSON.stringify([choice.instance_id, choice.model])}
            onChange={e => {
              const found = choices.find(c => c.value === e.target.value);
              if (!found) return;
              onChange(value.map((item, i) => i === index ? {
                provider: found.provider.provider, instance_id: found.provider.instance_id, model: found.model.slug, options: {},
              } : item));
            }}>
            {!selected && <option value={JSON.stringify([choice.instance_id, choice.model])}>{choice.instance_id} · {choice.model}</option>}
            {choices.map(c => <option key={c.value} value={c.value}>{c.provider.label} · {c.model.name}</option>)}
          </select>
          <button type="button" disabled={index === 0} onClick={() => move(index, -1)} className="text-sm disabled:opacity-30" aria-label={`Move fallback ${index + 1} up`}>↑</button>
          <button type="button" disabled={index === value.length - 1} onClick={() => move(index, 1)} className="text-sm disabled:opacity-30" aria-label={`Move fallback ${index + 1} down`}>↓</button>
          <button type="button" onClick={() => onChange(value.filter((_, i) => i !== index))} className="text-sm text-error">Remove</button>
        </div>
        {unavailable && <p className="text-xs text-muted">Unavailable in this sandbox: sign-in or model is missing, disabled, or needs authentication.</p>}
        {selected?.model.capabilities?.optionDescriptors?.filter(d => /reason|think|effort/i.test(d.id + d.label) && d.options?.length).map(d =>
          <label key={d.id} className="inline-flex items-center gap-2 text-xs mr-3">{d.label}
            <select className={input} value={String(choice.options[d.id] ?? "")} onChange={e => {
              const options = { ...choice.options };
              if (e.target.value === "") delete options[d.id];
              else options[d.id] = d.options?.find(o => String(o.id) === e.target.value)?.id ?? e.target.value;
              onChange(value.map((item, i) => i === index ? { ...item, options } : item));
            }}><option value="">Default</option>{d.options?.map(o => <option key={String(o.id)} value={String(o.id)}>{o.label}</option>)}</select>
          </label>)}
      </div>;
    })}
    <button type="button" className="text-sm text-primary disabled:opacity-50" disabled={!choices.length || value.length >= 8} onClick={() => {
      const c = choices.find(c => !value.some(v => v.instance_id === c.provider.instance_id && v.model === c.model.slug));
      if (c) onChange([...value, { provider: c.provider.provider, instance_id: c.provider.instance_id, model: c.model.slug, options: {} }]);
    }}>+ Add fallback model</button>
  </div>;
}
