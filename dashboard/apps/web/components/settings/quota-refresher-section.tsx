"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { QUOTA_PING_PROVIDERS, type QuotaPingProvider, type QuotaPolicy } from "@dashboard/types";
import { Loader2 } from "lucide-react";
import { useOptionalQuotas } from "@/components/quota-provider";
import {
  MAX_INTERVAL_MINUTES,
  INTERVAL_STEP_MINUTES,
  MIN_INTERVAL_MINUTES,
  QUOTA_PROVIDER_LABELS,
  hasErrors,
  loadQuotaPolicy,
  policiesEqual,
  saveQuotaPolicy,
  timeZoneOptions,
  validatePolicy,
} from "@/lib/quota-policy";
import { SettingsSection } from "./section-nav";
import { settingsSectionMeta } from "./sections";
import { useOptionalSettingsDrafts } from "./settings-drafts";

export const QUOTA_REFRESHER_SECTION_ID = "settings-quota-refresher";

const field =
  "bg-canvas border border-hairline focus:border-primary rounded-lg px-3 py-2.5 sm:py-2 text-base sm:text-sm text-ink focus:outline-none disabled:opacity-50";
const button =
  "inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-sm font-semibold transition-colors disabled:opacity-50";

function PingSwitch({ provider, checked, onChange }: { provider: QuotaPingProvider; checked: boolean; onChange: (on: boolean) => void }) {
  const label = `${QUOTA_PROVIDER_LABELS[provider]} pings`;
  return (
    <button
      type="button"
      role="switch"
      aria-label={label}
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="inline-flex min-h-[44px] w-full items-center gap-3 rounded-lg border border-hairline bg-surface-card px-3 py-2 text-sm font-medium text-ink transition-colors hover:bg-canvas"
    >
      <span aria-hidden="true" className={`relative inline-flex h-6 w-10 shrink-0 items-center rounded-full transition-colors ${checked ? "bg-primary" : "bg-muted-soft"}`}>
        <span className={`h-4 w-4 rounded-full bg-white shadow-sm transition-transform ${checked ? "translate-x-5" : "translate-x-1"}`} />
      </span>
      <span>{label}</span>
      <span className="ml-auto text-xs text-muted">{checked ? "On" : "Off"}</span>
    </button>
  );
}

/** The Quota Refresher settings form. It holds no state of its own: the section owns load, draft and save. */
export function QuotaRefresherForm({
  policy,
  dirty,
  saving,
  error,
  notice,
  onChange,
  onSave,
}: {
  policy: QuotaPolicy;
  dirty: boolean;
  saving: boolean;
  error: string;
  notice: string;
  onChange: (policy: QuotaPolicy) => void;
  onSave: () => void;
}) {
  const errors = validatePolicy(policy);
  const period = policy.no_ping;
  const zones = useMemo(() => timeZoneOptions(period.timezone), [period.timezone]);
  const setPing = (provider: QuotaPingProvider, on: boolean) =>
    onChange({ ...policy, ping: { ...policy.ping, [provider]: on } });
  const setPeriod = (patch: Partial<QuotaPolicy["no_ping"]>) => onChange({ ...policy, no_ping: { ...period, ...patch } });
  const interval = Number.isNaN(policy.interval_minutes) ? "" : policy.interval_minutes;

  return (
    <div className="space-y-5">
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-ink">Quota Pings</legend>
        <p className="text-xs text-muted">
          A provider with pings off is still checked, but it gets no pings, including from Run Refresher Now.
        </p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {QUOTA_PING_PROVIDERS.map((provider) => (
            <PingSwitch key={provider} provider={provider} checked={policy.ping[provider]} onChange={(on) => setPing(provider, on)} />
          ))}
        </div>
        <p className="text-xs text-muted">
          An OpenCode ping is a real request that spends OpenCode Go allowance, which live sandboxes share.
        </p>
      </fieldset>

      <div className="space-y-1.5">
        <label htmlFor="settings-quota-interval" className="text-sm font-medium text-ink">Ping interval</label>
        <div className="flex items-center gap-2">
          <input
            id="settings-quota-interval"
            type="number"
            inputMode="numeric"
            min={MIN_INTERVAL_MINUTES}
            max={MAX_INTERVAL_MINUTES}
            step={INTERVAL_STEP_MINUTES}
            value={interval}
            aria-invalid={!!errors.interval}
            aria-describedby="settings-quota-interval-help"
            onChange={(e) => onChange({ ...policy, interval_minutes: e.target.value === "" ? Number.NaN : Number(e.target.value) })}
            className={`${field} w-28`}
          />
          <span className="text-sm text-muted">minutes</span>
        </div>
        <p id="settings-quota-interval-help" className="text-xs text-muted">
          Scheduled runs check quotas and send eligible pings this often (in steps of 5 minutes).
        </p>
        {errors.interval && <p role="status" className="text-xs text-error">{errors.interval}</p>}
      </div>

      <div className="space-y-2">
        <label htmlFor="settings-quota-no-ping-enabled" className="inline-flex min-h-[44px] items-center gap-2 text-sm font-medium text-ink">
          <input
            id="settings-quota-no-ping-enabled"
            type="checkbox"
            checked={period.enabled}
            onChange={(e) => setPeriod({ enabled: e.target.checked })}
            className="h-4 w-4"
          />
          No-ping period
        </label>
        <p className="text-xs text-muted">
          Scheduled runs still check quotas in this period but send no pings. It can wrap past midnight, such as 22:00 to 06:00. Run Refresher Now ignores it.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <div className="space-y-1">
            <label htmlFor="settings-quota-no-ping-start" className="block text-xs text-muted">From</label>
            <input id="settings-quota-no-ping-start" type="time" value={period.start} disabled={!period.enabled}
              aria-invalid={!!errors.start || !!errors.period} onChange={(e) => setPeriod({ start: e.target.value })} className={field} />
          </div>
          <div className="space-y-1">
            <label htmlFor="settings-quota-no-ping-end" className="block text-xs text-muted">To</label>
            <input id="settings-quota-no-ping-end" type="time" value={period.end} disabled={!period.enabled}
              aria-invalid={!!errors.end || !!errors.period} onChange={(e) => setPeriod({ end: e.target.value })} className={field} />
          </div>
          <div className="space-y-1 min-w-0">
            <label htmlFor="settings-quota-no-ping-timezone" className="block text-xs text-muted">Timezone</label>
            <select id="settings-quota-no-ping-timezone" value={period.timezone} disabled={!period.enabled}
              aria-invalid={!!errors.timezone} onChange={(e) => setPeriod({ timezone: e.target.value })} className={`${field} max-w-full`}>
              {zones.map((zone) => <option key={zone} value={zone}>{zone}</option>)}
            </select>
          </div>
        </div>
        {(errors.start || errors.end || errors.period || errors.timezone) && (
          <p role="status" className="text-xs text-error">{errors.period ?? errors.start ?? errors.end ?? errors.timezone}</p>
        )}
      </div>

      {error && <div role="alert" className="p-3 rounded-lg bg-error/10 border border-error/30 text-xs text-error break-words">{error}</div>}
      {notice && !dirty && <p role="status" className="text-xs text-muted">{notice}</p>}

      <div className="flex flex-col sm:flex-row sm:items-center gap-2.5">
        <button
          id="settings-quota-save-btn"
          type="button"
          disabled={saving || !dirty || hasErrors(errors)}
          onClick={onSave}
          className={`${button} bg-primary hover:bg-primary-active text-on-primary`}
        >
          {saving && <Loader2 className="w-4 h-4 animate-spin" />}
          {saving ? "Saving…" : "Save Quota Refresher"}
        </button>
        {dirty && !saving && <span className="text-xs text-muted">Unsaved changes</span>}
      </div>
    </div>
  );
}

/**
 * Quota Refresher settings (ADR 0127, ADR 0143). Preserves unsaved edits via SettingsDraftsProvider
 * when inside Factory Settings, or owns its own load/draft state when rendered standalone.
 */
export function QuotaRefresherSection() {
  const quotas = useOptionalQuotas();
  const shared = useOptionalSettingsDrafts()?.quota ?? null;
  const sectionRef = useRef<HTMLDivElement>(null);
  const [localSaved, setLocalSaved] = useState<QuotaPolicy | null>(null);
  const [localDraft, setLocalDraft] = useState<QuotaPolicy | null>(null);
  const [localLoadError, setLocalLoadError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [localNotice, setLocalNotice] = useState("");

  const saved = shared ? shared.saved : localSaved;
  const draft = shared ? shared.draft : localDraft;
  const loadError = shared ? shared.loadError : localLoadError;
  const notice = shared ? shared.notice : localNotice;
  const setSaved = shared ? shared.setSaved : setLocalSaved;
  const setDraft = shared ? shared.setDraft : setLocalDraft;
  const setNotice = shared ? shared.setNotice : setLocalNotice;
  const loaded = saved !== null;

  useEffect(() => {
    if (shared) return;
    let live = true;
    loadQuotaPolicy().then(
      (policy) => { if (live) { setLocalSaved(policy); setLocalLoadError(""); } },
      (err) => { if (live) setLocalLoadError(err instanceof Error ? err.message : "Quota Refresher settings are unavailable."); },
    );
    return () => { live = false; };
  }, [attempt, shared]);

  // The Quota page links here; the section only exists once the page has rendered, so scroll on arrival.
  useEffect(() => {
    if (loaded && window.location.hash === `#${QUOTA_REFRESHER_SECTION_ID}`) sectionRef.current?.scrollIntoView();
  }, [loaded]);

  const policy = draft ?? saved;
  const dirty = !!saved && !!draft && !policiesEqual(draft, saved);

  async function save() {
    if (!policy || !dirty || saving || hasErrors(validatePolicy(policy))) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      setSaved(await saveQuotaPolicy(policy));
      setDraft(null);
      setNotice("Quota Refresher settings saved.");
      void quotas?.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Saving Quota Refresher settings failed.");
    } finally {
      setSaving(false);
    }
  }

  const meta = settingsSectionMeta("quota-refresher");

  return (
    <SettingsSection
      id={QUOTA_REFRESHER_SECTION_ID}
      title={meta.label}
      groupLabel="Integrations"
      description={meta.description}
    >
      <div
        ref={sectionRef}
        className="bg-surface-soft border border-hairline rounded-2xl p-4 sm:p-6 shadow-sm space-y-4"
      >
        {policy ? (
          <QuotaRefresherForm
            policy={policy}
            dirty={dirty}
            saving={saving}
            error={error}
            notice={notice}
            onChange={(next) => { setDraft(next); setNotice(""); }}
            onSave={() => void save()}
          />
        ) : loadError ? (
          <div role="alert" className="space-y-2">
            <p className="text-xs text-error break-words">{loadError}</p>
            <button
              type="button"
              onClick={() => {
                if (shared) shared.reload();
                else { setLocalLoadError(""); setAttempt((n) => n + 1); }
              }}
              className={`${button} bg-surface-card border border-hairline text-ink hover:bg-canvas`}
            >
              Try again
            </button>
          </div>
        ) : (
          <p role="status" className="text-sm text-muted">Loading Quota Refresher settings…</p>
        )}
      </div>
    </SettingsSection>
  );
}
