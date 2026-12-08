"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { UsageReportResponseSchema, type UsageReport } from "@dashboard/types";
import { UsageView } from "@/components/usage-view";
import { extractApiError } from "@/lib/format";

function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export default function UsagePage() {
  const [report, setReport] = useState<UsageReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [timeZone, setTimeZone] = useState("UTC");
  const timeZoneRef = useRef("UTC");
  const inFlight = useRef(false);

  const refresh = useCallback(async ({ initial = false, zone }: { initial?: boolean; zone?: string } = {}) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setRefreshing(true);
    if (initial) setLoading(true);
    try {
      if (initial) {
        // Show the last successful report immediately, then recalculate it.
        try {
          const cached = await fetch("/api/usage/report", {
            cache: "no-store",
            signal: AbortSignal.timeout(120_000),
          });
          if (cached.ok) {
            const parsed = UsageReportResponseSchema.parse(await cached.json());
            if (parsed.report) setReport(parsed.report);
          }
        } catch {
          // The refresh below reports the actionable error.
        }
      }
      const response = await fetch("/api/usage/report/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ time_zone: zone || timeZoneRef.current }),
        signal: AbortSignal.timeout(120_000),
      });
      if (!response.ok) throw new Error((await extractApiError(response)).message);
      const parsed = UsageReportResponseSchema.parse(await response.json());
      if (!parsed.report) throw new Error("The backend returned no usage report.");
      setReport(parsed.report);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Usage report unavailable");
    } finally {
      inFlight.current = false;
      setRefreshing(false);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const zone = browserTimeZone();
    timeZoneRef.current = zone;
    const timer = setTimeout(() => {
      setTimeZone(zone);
      void refresh({ initial: true, zone });
    }, 0);
    return () => clearTimeout(timer);
  }, [refresh]);

  return (
    <UsageView
      report={report}
      error={error}
      loading={loading}
      refreshing={refreshing}
      timeZone={timeZone}
      onRefresh={() => void refresh()}
    />
  );
}
