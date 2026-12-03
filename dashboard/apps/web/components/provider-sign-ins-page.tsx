"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import type {
  ProviderLoginAttemptBase,
  ProviderSignInPool,
  ProviderSignInView,
} from "@dashboard/types";
import { useModalProfile } from "@/hooks/use-dashboard";
import { useProviderManifest } from "@/hooks/use-provider-manifest";
import { LocalFactoryStatusNotice } from "@/components/local-factory-status-notice";
import { PoolPrefixSetting } from "@/components/pool-prefix-setting";
import type { PoolSignInUi } from "@/components/provider-ui";
import { useSearchQuery } from "@/components/search-query";
import { extractApiError } from "@/lib/format";

// Resolves to the parsed response body on success and false on failure.
export type SignInActionFn = (path: string, extraBody?: Record<string, unknown>) => Promise<unknown>;

export interface ProviderSignInCardProps<TAttempt extends ProviderLoginAttemptBase> {
  row: ProviderSignInView<TAttempt>;
  busy: boolean;
  now: number;
  act: SignInActionFn;
}

/** The Sign-in page of a Provider with a Sign-in Pool, configured by its PROVIDER_UI row (ADR 0149). */
export function ProviderSignInsPage({ ui }: { ui: PoolSignInUi }) {
  const {
    title,
    subtitle,
    apiBase,
    selectId,
    searchPrefix,
    loadingLabel,
    unavailableLabel,
    guidanceText,
    prefixSetting,
    Card,
  } = ui;
  const manifest = useProviderManifest();
  const {
    selected: selectedProfile,
    select: selectProfile,
    profiles,
    loaded: profilesLoaded,
  } = useModalProfile();
  const { searchQuery } = useSearchQuery();
  const activeDefaultProfile =
    profiles.find((p) => p.active)?.name ?? profiles[0]?.name ?? null;
  const targetProfile =
    selectedProfile === "all" ? activeDefaultProfile : selectedProfile || null;
  const ready = selectedProfile !== "all" || profilesLoaded;
  const scopeKey = JSON.stringify([ready ? targetProfile : "waiting"]);
  const currentKey = useRef(scopeKey);
  const reqSeqRef = useRef(0);
  const inFlightKeyRef = useRef<string | null>(null);
  const [result, setResult] = useState<{
    key: string;
    pool: ProviderSignInPool;
  } | null>(null);
  const [error, setError] = useState<{ key: string; message: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const pool = result?.key === scopeKey ? result.pool : null;

  const load = useCallback(
    async ({ signal, manual = false }: { signal?: AbortSignal; manual?: boolean } = {}) => {
      if (!ready) return;
      if (!manual && inFlightKeyRef.current === scopeKey) return;
      inFlightKeyRef.current = scopeKey;
      const reqId = ++reqSeqRef.current;
      if (manual) setRefreshing(true);
      const query = targetProfile ? `?${new URLSearchParams({ profile: targetProfile })}` : "";
      try {
        const response = await fetch(`${apiBase}${query}`, { cache: "no-store", signal });
        if (!response.ok) throw new Error((await extractApiError(response)).message);
        const data: ProviderSignInPool = await response.json();
        if (!signal?.aborted && currentKey.current === scopeKey) {
          setResult({ key: scopeKey, pool: data });
          setError(null);
        }
      } catch (err) {
        if (!signal?.aborted && currentKey.current === scopeKey) {
          setError({
            key: scopeKey,
            message: err instanceof Error ? err.message : unavailableLabel,
          });
        }
      } finally {
        if (reqSeqRef.current === reqId) {
          inFlightKeyRef.current = null;
          setRefreshing(false);
        }
      }
    },
    [apiBase, ready, targetProfile, scopeKey, unavailableLabel],
  );

  useEffect(() => {
    currentKey.current = scopeKey;
    const controller = new AbortController();
    const initial = setTimeout(() => void load({ signal: controller.signal }), 0);
    const poll = setInterval(() => void load({ signal: controller.signal }), 3000);
    const clock = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      controller.abort();
      clearTimeout(initial);
      clearInterval(poll);
      clearInterval(clock);
    };
  }, [load, scopeKey]);

  const act: SignInActionFn = useCallback(
    async (path, extraBody) => {
      if (!pool || !ready) return false;
      setBusy(scopeKey);
      try {
        const response = await fetch(`${apiBase}/${path}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ profile: targetProfile, ...extraBody }),
        });
        if (!response.ok) throw new Error((await extractApiError(response)).message);
        const body: unknown = await response.json().catch(() => null);
        await load({ manual: true });
        return body ?? true;
      } catch (err) {
        if (currentKey.current === scopeKey) {
          setError({
            key: scopeKey,
            message: err instanceof Error ? err.message : "Login action failed",
          });
        }
        return false;
      } finally {
        setBusy((value) => (value === scopeKey ? null : value));
      }
    },
    [apiBase, load, pool, ready, scopeKey, targetProfile],
  );

  const query = searchQuery.toLowerCase().trim();
  // Once the Factory Backend has answered, a Provider without a pool there is a dashboard/backend mismatch.
  const undeclared = manifest !== null && !manifest.some((entry) => entry.id === ui.id && entry.pool !== null);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-hairline bg-surface-soft p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold">{title}</h2>
            <p className="text-sm text-muted mt-1">{subtitle}</p>
          </div>
          <div className="flex flex-wrap items-center gap-3 w-full sm:w-auto">
            <button
              type="button"
              disabled={refreshing || !ready}
              onClick={() => void load({ manual: true })}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-lg border border-hairline bg-canvas hover:bg-surface-card text-sm font-medium text-ink transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin text-primary" : ""}`} />
              <span>{refreshing ? "Refreshing…" : "Refresh"}</span>
            </button>
            <Link href="/quotas" className="text-sm text-primary-active underline">
              View Quotas
            </Link>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <label
            htmlFor={selectId}
            className="flex flex-wrap items-center gap-2 text-sm w-full sm:w-auto"
          >
            <span className="text-muted">Modal Profile</span>
            <select
              id={selectId}
              value={targetProfile ?? ""}
              disabled={profiles.length === 0}
              onChange={(e) => {
                if (e.target.value) selectProfile(e.target.value);
              }}
              className="w-full sm:w-auto min-w-0 rounded-lg border border-hairline bg-canvas px-3 py-2 sm:py-1.5 text-base sm:text-sm font-mono text-ink focus:outline-none focus:ring-2 focus:ring-primary/30 disabled:opacity-60"
            >
              {profiles.length === 0 ? (
                <option value="">Default Modal workspace</option>
              ) : (
                profiles.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.name}
                    {p.active ? " (active)" : ""}
                  </option>
                ))
              )}
            </select>
          </label>
        </div>
        {pool && (
          <p className="text-sm break-words">
            Destination: <strong>{pool.modal_profile ?? "Default Modal workspace"}</strong> ·
            Environment: <strong>{pool.environment}</strong> ·{" "}
            <code className="break-all">{pool.volume_prefix}-a/b/c</code>
          </p>
        )}
        <p className="text-xs text-muted">{guidanceText}</p>
        {pool?.local_factory && <LocalFactoryStatusNotice />}
        <PoolPrefixSetting settingKey={prefixSetting} pool={pool} />
      </section>
      {undeclared && (
        <p role="alert" className="rounded-lg border border-error p-3 text-error break-words">
          The Factory Backend does not declare a Sign-in Pool for this Provider.
        </p>
      )}
      {error?.key === scopeKey && (
        <p role="alert" className="rounded-lg border border-error p-3 text-error break-words">
          {error.message}
        </p>
      )}
      {(!ready || (!pool && error?.key !== scopeKey)) && (
        <p role="status" className="text-muted">
          {loadingLabel}
        </p>
      )}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {pool?.profiles
          .filter(
            (row) =>
              !query ||
              `${searchPrefix} sign-in ${row.profile} ${row.role} ${row.account ?? ""}`
                .toLowerCase()
                .includes(query),
          )
          .map((row) => (
            <Card
              key={`${scopeKey}:${row.profile}`}
              row={row}
              busy={busy === scopeKey}
              now={now}
              act={act}
            />
          ))}
      </div>
    </div>
  );
}
