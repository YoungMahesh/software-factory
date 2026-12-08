import { formatUsdCost } from "@/lib/format";
import { formatTokenCount, totalTokens, type UsageDayPoint } from "@/lib/usage";

export type UsageMetric = "tokens" | "cost";

export function UsageTrend({ series, metric }: { series: UsageDayPoint[]; metric: UsageMetric }) {
  if (series.length === 0) {
    return <p className="text-sm text-muted">No days to chart for this period.</p>;
  }

  const values = series.map((point) =>
    metric === "tokens" ? totalTokens(point.totals) : point.costUsd,
  );
  const max = Math.max(...values, 0);
  const label = (value: number) =>
    metric === "tokens" ? `${formatTokenCount(value)} tokens` : formatUsdCost(value);

  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <div
          role="list"
          aria-label={`Daily T3 Code ${metric === "tokens" ? "token" : "cost"} trend`}
          className="flex h-40 min-w-full items-end justify-center gap-1 border-b border-hairline pb-px"
        >
          {series.map((point) => {
            const value = metric === "tokens" ? totalTokens(point.totals) : point.costUsd;
            const height = max > 0 ? Math.max(value > 0 ? 1.5 : 0, (value / max) * 100) : 0;
            return (
              <div
                key={point.day}
                role="listitem"
                aria-label={`${point.day}: ${label(value)}`}
                title={`${point.day}: ${label(value)} · ${point.records.toLocaleString("en-US")} records`}
                className="group flex max-w-[96px] min-w-[7px] flex-1 items-end self-stretch"
              >
                <div
                  className="w-full rounded-t-sm bg-primary/70 transition-colors group-hover:bg-primary"
                  style={{ height: `${height}%` }}
                />
              </div>
            );
          })}
        </div>
      </div>
      <div className="flex justify-between gap-3 text-xs text-muted">
        <span>{series[0]?.day}</span>
        <span>{series[series.length - 1]?.day}</span>
      </div>
    </div>
  );
}
