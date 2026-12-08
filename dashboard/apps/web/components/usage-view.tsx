"use client";

import { useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import type { UsageReport } from "@dashboard/types";
import { UsageTrend, type UsageMetric } from "@/components/usage-trend";
import { formatDate, formatUsdCost } from "@/lib/format";
import {
  filterUsageBuckets,
  formatTokenCount,
  formatTokenInteger,
  shiftDay,
  totalTokens,
  todayInZone,
  usageBreakdown,
  usageDailySeries,
  usageModels,
  usageProviderLabel,
  usageProviders,
  usageRangeBounds,
  type UsageProviderGroup,
  type UsageRangeId,
  type UsageSummary,
} from "@/lib/usage";

interface UsageViewProps {
  report: UsageReport | null;
  error: string | null;
  loading: boolean;
  refreshing: boolean;
  timeZone: string;
  onRefresh: () => void;
}

const RANGES: { id: UsageRangeId; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "7d", label: "7 days" },
  { id: "30d", label: "30 days" },
  { id: "all", label: "All retained" },
  { id: "custom", label: "Custom" },
];

const numberCell = "px-3 py-2 text-right font-mono text-xs text-body whitespace-nowrap";

export function UsageView({ report, error, loading, refreshing, timeZone, onRefresh }: UsageViewProps) {
  const [range, setRange] = useState<UsageRangeId>("today");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [provider, setProvider] = useState("all");
  const [model, setModel] = useState("all");
  const [metric, setMetric] = useState<UsageMetric>("tokens");

  const zone = report?.time_zone ?? timeZone;
  const today = todayInZone(zone);
  const buckets = useMemo(() => report?.buckets ?? [], [report]);
  const providers = useMemo(() => usageProviders(buckets), [buckets]);
  const effectiveProvider = provider !== "all" && !providers.includes(provider) ? "all" : provider;
  const models = useMemo(
    () => usageModels(buckets, effectiveProvider),
    [buckets, effectiveProvider],
  );
  const effectiveModel = model !== "all" && !models.includes(model) ? "all" : model;
  const bounds = usageRangeBounds(range, zone, {
    customFrom: customFrom || today,
    customTo: customTo || today,
  });
  const rangeFrom = bounds.from;
  const rangeTo = bounds.to;
  const filtered = useMemo(
    () =>
      filterUsageBuckets(buckets, {
        from: rangeFrom,
        to: rangeTo,
        provider: effectiveProvider,
        model: effectiveModel,
      }),
    [buckets, rangeFrom, rangeTo, effectiveProvider, effectiveModel],
  );
  const breakdown = useMemo(() => usageBreakdown(filtered), [filtered]);
  const series = useMemo(
    () => usageDailySeries(filtered, { from: rangeFrom, to: rangeTo }),
    [filtered, rangeFrom, rangeTo],
  );
  const totals = useMemo(
    () => breakdown.reduce(
      (acc, group) => ({
        tokens: acc.tokens + totalTokens(group.totals),
        cost: acc.cost + group.costUsd,
        records: acc.records + group.records,
        unpriced: acc.unpriced + group.unpricedTokens,
      }),
      { tokens: 0, cost: 0, records: 0, unpriced: 0 },
    ),
    [breakdown],
  );

  const chooseRange = (next: UsageRangeId) => {
    if (next === "custom" && (!customFrom || !customTo)) {
      setCustomFrom(shiftDay(today, -29));
      setCustomTo(today);
    }
    setRange(next);
  };

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-hairline bg-surface-soft p-4 sm:p-6 space-y-4">
        <div className="space-y-2">
          <h2 className="text-lg font-semibold">T3 Code Usage</h2>
          <p className="max-w-3xl text-sm text-muted">
            Combined usage history stored on the Factory Host from Development Sandboxes across
            Modal Profiles. T3 Code calculates the token and USD figures from its own usage
            records.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-3">
          <div className="space-y-1">
            <span className="block text-xs font-medium text-muted">Period</span>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Usage period">
              {RANGES.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={range === item.id}
                  onClick={() => chooseRange(item.id)}
                  className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors ${
                    range === item.id
                      ? "bg-primary text-on-primary border-primary"
                      : "bg-canvas border-hairline text-muted hover:text-ink"
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          {range === "custom" && (
            <div className="flex flex-wrap items-end gap-2">
              <label className="text-xs text-muted">
                <span className="mb-1 block font-medium">From</span>
                <input
                  type="date"
                  value={customFrom}
                  max={customTo || undefined}
                  onChange={(event) => setCustomFrom(event.target.value)}
                  className="rounded-lg border border-hairline bg-canvas px-2.5 py-1.5 text-sm text-ink"
                />
              </label>
              <label className="text-xs text-muted">
                <span className="mb-1 block font-medium">To</span>
                <input
                  type="date"
                  value={customTo}
                  min={customFrom || undefined}
                  onChange={(event) => setCustomTo(event.target.value)}
                  className="rounded-lg border border-hairline bg-canvas px-2.5 py-1.5 text-sm text-ink"
                />
              </label>
            </div>
          )}

          <label className="text-xs text-muted">
            <span className="mb-1 block font-medium">Provider</span>
            <select
              value={effectiveProvider}
              onChange={(event) => {
                setProvider(event.target.value);
                setModel("all");
              }}
              className="min-w-36 rounded-lg border border-hairline bg-canvas px-2.5 py-2 text-sm text-ink"
            >
              <option value="all">All providers</option>
              {providers.map((item) => (
                <option key={item} value={item}>
                  {usageProviderLabel(item)}
                </option>
              ))}
            </select>
          </label>

          <label className="text-xs text-muted">
            <span className="mb-1 block font-medium">Model</span>
            <select
              value={effectiveModel}
              onChange={(event) => setModel(event.target.value)}
              className="min-w-40 rounded-lg border border-hairline bg-canvas px-2.5 py-2 text-sm text-ink"
            >
              <option value="all">All models</option>
              {models.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>

          <button
            type="button"
            disabled={refreshing}
            onClick={onRefresh}
            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-hairline bg-canvas px-3 py-2 text-sm font-medium text-ink transition-colors hover:bg-surface-card disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin text-primary" : ""}`} />
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
        </div>

        <p className="text-xs text-muted">
          {report
            ? `Calculated ${formatDate(report.generated_at)} · Days and Today use ${zone}.`
            : `No report calculated yet · Days and Today use ${zone}.`}
        </p>
      </section>

      {error && (
        <p role="alert" className="rounded-lg border border-error p-3 text-sm text-error break-words">
          {error}
          {report ? " Showing the previous report." : ""}
        </p>
      )}

      {!report && loading && (
        <p role="status" className="text-sm text-muted">Calculating the first usage report…</p>
      )}

      {report && (
        <>
          <section className="grid grid-cols-1 gap-3 sm:grid-cols-3" aria-label="Usage summary">
            <div className="rounded-xl border border-hairline bg-surface-soft p-4">
              <p className="text-xs font-medium text-muted">Total tokens</p>
              <p className="mt-1 text-2xl font-semibold" title={formatTokenInteger(totals.tokens)}>
                {formatTokenCount(totals.tokens)}
              </p>
              <p className="mt-1 text-xs text-muted">
                Input, cached input, cache creation, output, and reasoning
              </p>
            </div>
            <div className="rounded-xl border border-hairline bg-surface-soft p-4">
              <p className="text-xs font-medium text-muted">T3-reported cost</p>
              <p className="mt-1 text-2xl font-semibold">{formatUsdCost(totals.cost)}</p>
              <p className="mt-1 text-xs text-muted">
                T3 Code&apos;s USD estimate from its model rate table. Tokens from unpriced models
                count but contribute $0.
                {totals.unpriced > 0
                  ? ` ${formatTokenInteger(totals.unpriced)} unpriced tokens in this period.`
                  : ""}
              </p>
            </div>
            <div className="rounded-xl border border-hairline bg-surface-soft p-4">
              <p className="text-xs font-medium text-muted">Usage records</p>
              <p className="mt-1 text-2xl font-semibold">{totals.records.toLocaleString("en-US")}</p>
              <p className="mt-1 text-xs text-muted">Records counted by T3 Code</p>
            </div>
          </section>

          <section className="rounded-xl border border-hairline bg-surface-soft p-4 sm:p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="font-semibold">Daily trend</h3>
                <p className="text-xs text-muted">Each bar is one day in {zone}.</p>
              </div>
              <div className="flex gap-1.5" role="group" aria-label="Trend metric">
                {(["tokens", "cost"] as const).map((item) => (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={metric === item}
                    onClick={() => setMetric(item)}
                    className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors ${
                      metric === item
                        ? "bg-primary text-on-primary border-primary"
                        : "bg-canvas border-hairline text-muted hover:text-ink"
                    }`}
                  >
                    {item === "tokens" ? "Tokens" : "Cost"}
                  </button>
                ))}
              </div>
            </div>
            <UsageTrend series={series} metric={metric} />
          </section>

          <section className="rounded-xl border border-hairline bg-surface-soft overflow-hidden">
            <div className="border-b border-hairline p-4 sm:p-6">
              <h3 className="font-semibold">Provider and model breakdown</h3>
              <p className="text-xs text-muted">
                Provider subtotals include every model below them. Input means uncached input.
              </p>
            </div>
            {breakdown.length === 0 ? (
              <p className="p-6 text-sm text-muted">
                {buckets.length === 0
                  ? "No T3 Code usage has been recorded on the Factory Host yet."
                  : "No usage matches these filters."}
              </p>
            ) : (
              <>
                <div className="space-y-3 p-4 sm:hidden">
                  {breakdown.map((group) => (
                    <UsageProviderCard key={group.provider} group={group} />
                  ))}
                </div>
                <div className="hidden overflow-x-auto sm:block">
                  <table className="min-w-full text-left text-sm">
                    <thead className="bg-surface-card/60 text-[11px] uppercase tracking-wider text-muted">
                      <tr>
                        <th scope="col" className="px-3 py-3 font-semibold">Provider / model</th>
                        <th scope="col" className="px-3 py-3 text-right font-semibold">Input</th>
                        <th scope="col" className="px-3 py-3 text-right font-semibold">Cached input</th>
                        <th scope="col" className="px-3 py-3 text-right font-semibold">Cache creation</th>
                        <th scope="col" className="px-3 py-3 text-right font-semibold">Output</th>
                        <th scope="col" className="px-3 py-3 text-right font-semibold">Reasoning</th>
                        <th scope="col" className="px-3 py-3 text-right font-semibold">Total</th>
                        <th scope="col" className="px-3 py-3 text-right font-semibold">Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-hairline">
                      {breakdown.map((group) => (
                        <ProviderRows key={group.provider} group={group} />
                      ))}
                      <tr className="bg-surface-card/40 font-semibold">
                        <th scope="row" className="px-3 py-3 text-left">Selected period</th>
                        {[
                          breakdown.reduce((n, g) => n + g.totals.input_tokens, 0),
                          breakdown.reduce((n, g) => n + g.totals.cached_input_tokens, 0),
                          breakdown.reduce((n, g) => n + g.totals.cache_creation_tokens, 0),
                          breakdown.reduce((n, g) => n + g.totals.output_tokens, 0),
                          breakdown.reduce((n, g) => n + g.totals.reasoning_tokens, 0),
                          totals.tokens,
                        ].map((value, index) => (
                          <td key={index} className={numberCell}>{formatTokenInteger(value)}</td>
                        ))}
                        <td className={numberCell}>{formatUsdCost(totals.cost)}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function TokenGrid({ summary }: { summary: UsageSummary }) {
  const rows = [
    ["Input", summary.totals.input_tokens],
    ["Cached input", summary.totals.cached_input_tokens],
    ["Cache creation", summary.totals.cache_creation_tokens],
    ["Output", summary.totals.output_tokens],
    ["Reasoning", summary.totals.reasoning_tokens],
    ["Total", totalTokens(summary.totals)],
    ["Cost", formatUsdCost(summary.costUsd)],
  ] as const;
  return (
    <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-2 border-b border-hairline/60 py-0.5">
          <dt className="text-muted">{label}</dt>
          <dd className="font-mono text-body">
            {typeof value === "number" ? formatTokenInteger(value) : value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function UsageProviderCard({ group }: { group: UsageProviderGroup }) {
  return (
    <article className="space-y-3 rounded-lg border border-hairline bg-canvas p-3">
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="text-xs font-semibold uppercase tracking-wide">
          {usageProviderLabel(group.provider)}
        </h4>
        <span className="font-mono text-sm">{formatUsdCost(group.costUsd)}</span>
      </div>
      <TokenGrid summary={group} />
      {group.models.map((item) => (
        <div key={item.model} className="space-y-1.5 border-t border-hairline pt-2">
          <div className="flex items-baseline justify-between gap-2">
            <h5 className="break-words text-xs font-medium">{item.model}</h5>
            <span className="font-mono text-xs">{formatUsdCost(item.costUsd)}</span>
          </div>
          <TokenGrid summary={item} />
        </div>
      ))}
    </article>
  );
}

function ProviderRows({ group }: { group: UsageProviderGroup }) {
  return (
    <>
      <tr className="bg-surface-card/30">
        <th scope="row" className="px-3 py-2.5 text-left text-xs font-semibold uppercase tracking-wide text-ink">
          {usageProviderLabel(group.provider)}
        </th>
        <td className={numberCell}>{formatTokenInteger(group.totals.input_tokens)}</td>
        <td className={numberCell}>{formatTokenInteger(group.totals.cached_input_tokens)}</td>
        <td className={numberCell}>{formatTokenInteger(group.totals.cache_creation_tokens)}</td>
        <td className={numberCell}>{formatTokenInteger(group.totals.output_tokens)}</td>
        <td className={numberCell}>{formatTokenInteger(group.totals.reasoning_tokens)}</td>
        <td className={numberCell}>{formatTokenInteger(totalTokens(group.totals))}</td>
        <td className={numberCell}>{formatUsdCost(group.costUsd)}</td>
      </tr>
      {group.models.map((item) => (
        <tr key={`${group.provider}:${item.model}`}>
          <th scope="row" className="px-3 py-2 pl-6 text-left font-normal text-body">
            {item.model}
          </th>
          <td className={numberCell}>{formatTokenInteger(item.totals.input_tokens)}</td>
          <td className={numberCell}>{formatTokenInteger(item.totals.cached_input_tokens)}</td>
          <td className={numberCell}>{formatTokenInteger(item.totals.cache_creation_tokens)}</td>
          <td className={numberCell}>{formatTokenInteger(item.totals.output_tokens)}</td>
          <td className={numberCell}>{formatTokenInteger(item.totals.reasoning_tokens)}</td>
          <td className={numberCell}>{formatTokenInteger(totalTokens(item.totals))}</td>
          <td className={numberCell}>{formatUsdCost(item.costUsd)}</td>
        </tr>
      ))}
    </>
  );
}
