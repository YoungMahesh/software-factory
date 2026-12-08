import type { UsageBucket, UsageTokenTotals } from "@dashboard/types";

export type UsageRangeId = "today" | "7d" | "30d" | "all" | "custom";

export interface UsageRange {
  from: string | null;
  to: string | null;
}

export interface UsageFilters extends UsageRange {
  provider: string;
  model: string;
}

export interface UsageSummary {
  totals: UsageTokenTotals;
  costUsd: number;
  records: number;
  unpricedRecords: number;
  unpricedTokens: number;
}

export interface UsageModelGroup extends UsageSummary {
  model: string;
}

export interface UsageProviderGroup extends UsageSummary {
  provider: string;
  models: UsageModelGroup[];
}

export interface UsageDayPoint extends UsageSummary {
  day: string;
}

const EMPTY_TOTALS = (): UsageTokenTotals => ({
  input_tokens: 0,
  cached_input_tokens: 0,
  cache_creation_tokens: 0,
  output_tokens: 0,
  reasoning_tokens: 0,
});

export function emptyUsageSummary(): UsageSummary {
  return {
    totals: EMPTY_TOTALS(),
    costUsd: 0,
    records: 0,
    unpricedRecords: 0,
    unpricedTokens: 0,
  };
}

function addBucket(target: UsageSummary, bucket: UsageBucket): void {
  target.totals.input_tokens += bucket.totals.input_tokens;
  target.totals.cached_input_tokens += bucket.totals.cached_input_tokens;
  target.totals.cache_creation_tokens += bucket.totals.cache_creation_tokens;
  target.totals.output_tokens += bucket.totals.output_tokens;
  target.totals.reasoning_tokens += bucket.totals.reasoning_tokens;
  target.costUsd += bucket.cost_usd;
  target.records += bucket.records;
  target.unpricedRecords += bucket.unpriced_records;
  target.unpricedTokens += bucket.unpriced_tokens;
}

export function totalTokens(totals: UsageTokenTotals): number {
  return (
    totals.input_tokens +
    totals.cached_input_tokens +
    totals.cache_creation_tokens +
    totals.output_tokens +
    totals.reasoning_tokens
  );
}

/** Calendar day (`YYYY-MM-DD`) at `now` in the report time zone. */
export function todayInZone(timeZone: string, now: Date = new Date()): string {
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(now);
    const value = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
    return `${value("year")}-${value("month")}-${value("day")}`;
  } catch {
    return todayInZone("UTC", now);
  }
}

/** Shift a `YYYY-MM-DD` calendar day by a whole number of days. */
export function shiftDay(day: string, offset: number): string {
  const parsed = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return day;
  parsed.setUTCDate(parsed.getUTCDate() + offset);
  return parsed.toISOString().slice(0, 10);
}

export function usageRangeBounds(
  range: UsageRangeId,
  timeZone: string,
  options: { now?: Date; customFrom?: string; customTo?: string } = {},
): UsageRange {
  const today = todayInZone(timeZone, options.now ?? new Date());
  switch (range) {
    case "today":
      return { from: today, to: today };
    case "7d":
      return { from: shiftDay(today, -6), to: today };
    case "30d":
      return { from: shiftDay(today, -29), to: today };
    case "all":
      return { from: null, to: null };
    case "custom": {
      let from = options.customFrom || null;
      let to = options.customTo || null;
      if (from && to && from > to) [from, to] = [to, from];
      return { from, to };
    }
  }
}

export function filterUsageBuckets(buckets: UsageBucket[], filters: UsageFilters): UsageBucket[] {
  return buckets.filter((bucket) => {
    if (filters.from && bucket.day < filters.from) return false;
    if (filters.to && bucket.day > filters.to) return false;
    if (filters.provider !== "all" && bucket.provider !== filters.provider) return false;
    if (filters.model !== "all" && bucket.model !== filters.model) return false;
    return true;
  });
}

export function summarizeUsage(buckets: UsageBucket[]): UsageSummary {
  const summary = emptyUsageSummary();
  for (const bucket of buckets) addBucket(summary, bucket);
  return summary;
}


const PROVIDER_LABELS: Record<string, string> = {
  codex: "Codex",
  claude: "Claude",
  antigravity: "Antigravity",
  opencode: "OpenCode",
};

/** A Provider's dashboard label, falling back to the T3 Code provider id. */
export function usageProviderLabel(provider: string): string {
  return PROVIDER_LABELS[provider] ?? provider;
}

export function usageProviders(buckets: UsageBucket[]): string[] {
  return [...new Set(buckets.map((bucket) => bucket.provider))].sort();
}

export function usageModels(buckets: UsageBucket[], provider: string = "all"): string[] {
  return [
    ...new Set(
      buckets
        .filter((bucket) => provider === "all" || bucket.provider === provider)
        .map((bucket) => bucket.model),
    ),
  ].sort();
}

/** Provider subtotals with model rows, sorted by token volume. */
export function usageBreakdown(buckets: UsageBucket[]): UsageProviderGroup[] {
  const providers = new Map<string, UsageProviderGroup>();
  for (const bucket of buckets) {
    let provider = providers.get(bucket.provider);
    if (!provider) {
      provider = { ...emptyUsageSummary(), provider: bucket.provider, models: [] };
      providers.set(bucket.provider, provider);
    }
    addBucket(provider, bucket);
    let model = provider.models.find((item) => item.model === bucket.model);
    if (!model) {
      model = { ...emptyUsageSummary(), model: bucket.model };
      provider.models.push(model);
    }
    addBucket(model, bucket);
  }

  for (const provider of providers.values()) {
    provider.costUsd = roundCost(provider.costUsd);
    provider.models.sort(
      (a, b) => totalTokens(b.totals) - totalTokens(a.totals) || a.model.localeCompare(b.model),
    );
    provider.models.forEach((model) => {
      model.costUsd = roundCost(model.costUsd);
    });
  }
  return [...providers.values()].sort(
    (a, b) => totalTokens(b.totals) - totalTokens(a.totals) || a.provider.localeCompare(b.provider),
  );
}

/** One point per calendar day, filling days without usage with zero. */
export function usageDailySeries(buckets: UsageBucket[], range: UsageRange): UsageDayPoint[] {
  const days = buckets.map((bucket) => bucket.day);
  const from = range.from ?? (days.length ? days.reduce((a, b) => (a < b ? a : b)) : null);
  const to = range.to ?? (days.length ? days.reduce((a, b) => (a > b ? a : b)) : null);
  if (!from || !to || from > to) return [];

  const byDay = new Map<string, UsageDayPoint>();
  for (const bucket of buckets) {
    let point = byDay.get(bucket.day);
    if (!point) {
      point = { ...emptyUsageSummary(), day: bucket.day };
      byDay.set(bucket.day, point);
    }
    addBucket(point, bucket);
  }

  const series: UsageDayPoint[] = [];
  for (let day = from; day <= to; day = shiftDay(day, 1)) {
    const point = byDay.get(day);
    if (point) {
      point.costUsd = roundCost(point.costUsd);
      series.push(point);
    } else {
      series.push({ ...emptyUsageSummary(), day });
    }
  }
  return series;
}

export function roundCost(value: number): number {
  return Math.round((value + Number.EPSILON) * 1e9) / 1e9;
}

export function formatTokenCount(value: number): string {
  if (!Number.isFinite(value)) return "—";
  if (value < 1_000) return String(Math.round(value));
  if (value < 1_000_000) {
    const scaled = value / 1_000;
    return `${scaled >= 100 ? scaled.toFixed(0) : scaled.toFixed(1).replace(/\.0$/, "")}k`;
  }
  if (value < 1_000_000_000) {
    const scaled = value / 1_000_000;
    return `${scaled >= 100 ? scaled.toFixed(0) : scaled.toFixed(1).replace(/\.0$/, "")}M`;
  }
  const scaled = value / 1_000_000_000;
  return `${scaled >= 100 ? scaled.toFixed(0) : scaled.toFixed(1).replace(/\.0$/, "")}B`;
}

export function formatTokenInteger(value: number): string {
  return Number.isFinite(value) ? Math.round(value).toLocaleString("en-US") : "—";
}
