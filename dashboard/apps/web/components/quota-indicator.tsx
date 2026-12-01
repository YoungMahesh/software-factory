"use client";

import Link from "next/link";
import { useQuotas } from "./quota-provider";
import { formatDate } from "@/lib/format";

export function QuotaIndicator() {
  const { state, error } = useQuotas();
  const run = state?.last_run;
  const failed = error || state?.profiles.some((signIn) => signIn.error) || run?.status === "error" || run?.status === "partial";
  // With every provider's pings off the refresher only observes; the dot is muted like a paused one was.
  const pingsOff = !!state?.policy && !Object.values(state.policy.ping).some(Boolean);
  const numbers = state?.profiles.flatMap((p) => p.quota ? [p.quota.five_hour.remaining_pct] : []) ?? [];
  const fullLabel = error
    ? "Quotas unavailable"
    : state?.active_run
      ? "Checking quotas…"
      : failed
        ? "Quota error"
        : pingsOff
          ? "Quota pings off"
          : "Quotas";
  const compactLabel = error
    ? "Quotas off"
    : state?.active_run
      ? "Syncing…"
      : failed
        ? "Quota err"
        : pingsOff
          ? "Pings off"
          : "Quotas";
  return (
    <Link
      href="/quotas"
      className="inline-flex items-center gap-1.5 rounded-lg border border-hairline bg-canvas hover:bg-surface-card px-2 py-1.5 text-xs text-muted hover:text-ink transition-colors whitespace-nowrap flex-shrink-0"
      title={error ?? `Last quota run: ${run ? formatDate(run.started_at) : "Never"}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full flex-shrink-0 ${failed ? "bg-error" : state && !pingsOff ? "bg-success" : "bg-muted-soft"}`} />
      <span className="sm:hidden">{compactLabel}</span>
      <span className="hidden sm:inline">{fullLabel}</span>
      {numbers.length > 0 && <span className="font-mono text-ink tabular-nums">{Math.min(...numbers).toFixed(0)}%</span>}
      {run && <span className="hidden xl:inline">· {formatDate(run.started_at)}</span>}
    </Link>
  );
}
