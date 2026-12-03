import type { FallbackPolicy, FallbackProvider, ModelChoice } from "@dashboard/types";

/** Saved rules and the selected sandbox may name models newer than the host's launch catalog. */
export function fallbackStartingModels(host: ModelChoice[], policy: FallbackPolicy | null, providers: FallbackProvider[], current?: { provider: string; model: string }): ModelChoice[] {
  const choices = [...host];
  const add = (provider: string, model: string, label: string) => {
    if (!choices.some(c => c.provider === provider && c.model === model)) {
      choices.push({ provider, model, label, is_default: false, thought_levels: [] });
    }
  };
  for (const p of providers.filter(p => p.ready && p.enabled && p.installed)) {
    for (const m of p.models) add(p.provider, m.slug, `${p.provider} · ${m.name}`);
  }
  for (const rule of policy?.rules ?? []) add(rule.provider, rule.model, `${rule.provider} · ${rule.model}`);
  if (current) add(current.provider, current.model, `${current.provider} · ${current.model} (selected)`);
  return choices;
}
