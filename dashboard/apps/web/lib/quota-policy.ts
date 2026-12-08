import { FACTORY_DEFAULT_TIMEZONE, QuotaPolicySchema, type QuotaPingProvider, type QuotaPolicy } from "@dashboard/types";
import { extractApiError, formatDate } from "@/lib/format";
import { providerLabelsFor, providersFor } from "@/lib/provider-ui";

export const MIN_INTERVAL_MINUTES = 5;
export const MAX_INTERVAL_MINUTES = 360;
/** The in-process Quota Refresher timer ticks every 5 minutes, so only multiples of this step are meaningful. */
export const INTERVAL_STEP_MINUTES = 5;

const quotaProviderIds = providersFor("quota");
export const QUOTA_PROVIDERS: readonly QuotaPingProvider[] = quotaProviderIds;
export const QUOTA_PROVIDER_LABELS: Record<QuotaPingProvider, string> = providerLabelsFor(quotaProviderIds);

/** Used when the browser cannot list timezones. The factory default timezone and UTC are always offered. */
const FALLBACK_TIME_ZONES = [
  "UTC",
  FACTORY_DEFAULT_TIMEZONE,
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
  "Europe/Berlin",
  "Europe/London",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "America/New_York",
];

/** Timezone names for the No-ping period select; `current` keeps a saved zone selectable. */
export function timeZoneOptions(current?: string): string[] {
  let zones: string[] = [];
  try {
    zones = Intl.supportedValuesOf("timeZone");
  } catch {
    // Older browsers lack the list; the fallback below covers them.
  }
  if (zones.length === 0) zones = FALLBACK_TIME_ZONES;
  return [...new Set([...zones, "UTC", FACTORY_DEFAULT_TIMEZONE, ...(current ? [current] : [])])].sort();
}

export interface PolicyErrors {
  interval?: string;
  start?: string;
  end?: string;
  period?: string;
  timezone?: string;
}

const CLOCK_TIME = /^([01]\d|2[0-3]):[0-5]\d$/;

function isTimeZone(name: string): boolean {
  if (!name.trim()) return false;
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: name });
    return true;
  } catch {
    return false;
  }
}

/** The same rules the Factory Backend enforces on save, so mistakes show before the request. */
export function validatePolicy(policy: QuotaPolicy): PolicyErrors {
  const errors: PolicyErrors = {};
  const { interval_minutes: interval, no_ping: period } = policy;
  if (
    !Number.isInteger(interval) ||
    interval < MIN_INTERVAL_MINUTES ||
    interval > MAX_INTERVAL_MINUTES ||
    interval % INTERVAL_STEP_MINUTES !== 0
  ) {
    errors.interval = `Must be a multiple of ${INTERVAL_STEP_MINUTES} between ${MIN_INTERVAL_MINUTES} and ${MAX_INTERVAL_MINUTES}.`;
  }
  if (!CLOCK_TIME.test(period.start)) errors.start = "Choose a start time.";
  if (!CLOCK_TIME.test(period.end)) errors.end = "Choose an end time.";
  if (!isTimeZone(period.timezone)) errors.timezone = "Choose a timezone.";
  if (period.enabled && !errors.start && !errors.end && period.start === period.end) {
    errors.period = "Start and end times must differ.";
  }
  return errors;
}

export const hasErrors = (errors: PolicyErrors): boolean => Object.keys(errors).length > 0;

export function policiesEqual(a: QuotaPolicy, b: QuotaPolicy): boolean {
  return (
    QUOTA_PROVIDERS.every((provider) => a.ping[provider] === b.ping[provider]) &&
    a.interval_minutes === b.interval_minutes &&
    a.no_ping.enabled === b.no_ping.enabled &&
    a.no_ping.start === b.no_ping.start &&
    a.no_ping.end === b.no_ping.end &&
    a.no_ping.timezone === b.no_ping.timezone
  );
}

/** The exact body of `PUT /api/quotas/policy`: the full policy and nothing else. */
export function policyRequestBody(policy: QuotaPolicy): QuotaPolicy {
  const { ping, interval_minutes, no_ping } = policy;
  return {
    ping: Object.fromEntries(
      QUOTA_PROVIDERS.map((provider) => [provider, ping[provider]]),
    ) as QuotaPolicy["ping"],
    interval_minutes,
    no_ping: { enabled: no_ping.enabled, start: no_ping.start, end: no_ping.end, timezone: no_ping.timezone },
  };
}

/** `00:00-06:00 Asia/Kolkata`, or `Off` when scheduled runs may ping at any hour. */
export function noPingLabel(policy: QuotaPolicy): string {
  const { enabled, start, end, timezone } = policy.no_ping;
  return enabled ? `${start}-${end} ${timezone}` : "Off";
}

export function policyLine(policy: QuotaPolicy): string {
  return `Every ${policy.interval_minutes} minutes · No-ping period ${noPingLabel(policy)} · Weekly guard 3%`;
}

/** Provider labels split by whether Quota Pings are on, in display order. */
export function pingProviders(policy: QuotaPolicy): { on: string[]; off: string[] } {
  const on: string[] = [];
  const off: string[] = [];
  for (const provider of QUOTA_PROVIDERS) {
    (policy.ping[provider] ? on : off).push(QUOTA_PROVIDER_LABELS[provider]);
  }
  return { on, off };
}

/** What a settings-history row says. Rows written before the Quota Refresher had settings carry `enabled` only. */
export function settingChangeSummary(change: { summary?: string; enabled?: boolean }): string {
  if (change.summary?.trim()) return change.summary;
  if (typeof change.enabled === "boolean") {
    return change.enabled ? "Automatic Refresher turned on" : "Automatic Refresher turned off";
  }
  return "Settings changed";
}

/** The next scheduled run, or when none is known or it is overdue, that it is due at the next check. */
export function nextScheduledText(next: string | null | undefined, now: number): string {
  const due = next ? Date.parse(next) : Number.NaN;
  return Number.isNaN(due) || due <= now ? "Due at the next scheduler check" : formatDate(next);
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const detail = (await response.clone().json())?.detail;
    if (Array.isArray(detail)) {
      const messages = detail.map((item) => (typeof item?.msg === "string" ? item.msg : "")).filter(Boolean);
      if (messages.length > 0) return messages.join("; ");
    }
  } catch {
    // Fall through to the generic reader.
  }
  return (await extractApiError(response)).message;
}

async function readPolicy(response: Response): Promise<QuotaPolicy> {
  if (!response.ok) throw new Error(await errorMessage(response));
  const parsed = QuotaPolicySchema.safeParse(((await response.json()) as { policy?: unknown } | null)?.policy);
  if (!parsed.success) throw new Error("This Factory Backend does not report Quota Refresher settings.");
  return parsed.data;
}

export async function loadQuotaPolicy(): Promise<QuotaPolicy> {
  return readPolicy(await fetch("/api/quotas", { cache: "no-store" }));
}

/** Save the full policy; resolves to the policy the Factory Backend stored. */
export async function saveQuotaPolicy(policy: QuotaPolicy): Promise<QuotaPolicy> {
  return readPolicy(
    await fetch("/api/quotas/policy", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(policyRequestBody(policy)),
    }),
  );
}
