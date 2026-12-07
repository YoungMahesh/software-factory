"use client";

import { useEffect, useRef } from "react";
import { RefreshCw, Trash2 } from "lucide-react";
import type { T3ConnectDevice, T3ConnectDevicesResponse, T3ConnectView } from "@/lib/t3-connect";
import { formatDate } from "@/lib/format";

function planLabel(plan: T3ConnectDevicesResponse["capacity"]["plan"]): string {
  switch (plan) {
    case "free":
      return "Free plan";
    case "pro":
      return "T3 Chat Pro";
    case "premier":
      return "T3 Chat Premier";
    case "override":
      return "Custom override";
    default:
      return "Unknown plan";
  }
}

export function T3ConnectDevicesPanel({
  view,
  devices,
  loading,
  error,
  busy,
  removing,
  removalErrors,
  onRefresh,
  onRemove,
}: {
  view: T3ConnectView;
  devices: T3ConnectDevicesResponse | null;
  loading: boolean;
  error: string | null;
  busy: boolean;
  removing: string[];
  removalErrors: Record<string, string>;
  onRefresh: () => void;
  onRemove: (device: T3ConnectDevice, options?: { skipConfirm?: boolean }) => void;
}) {
  const previousLinks = useRef(new Map<string, string>());
  const previousAccountKey = useRef<string | null>(null);
  const refreshRef = useRef(onRefresh);

  useEffect(() => {
    refreshRef.current = onRefresh;
  }, [onRefresh]);

  useEffect(() => {
    const eligible = view.status === "signed_in" || view.status === "disconnect_pending";
    const accountKey = eligible ? (view.account?.user_id ?? view.status) : null;
    const previous = previousLinks.current;
    const completed = view.links.some(
      (link) =>
        link.sandbox_id &&
        link.status &&
        (link.status === "linked" || link.status === "unlinked") &&
        ["linking", "unlinking"].includes(previous.get(link.sandbox_id) ?? ""),
    );
    if (eligible && (accountKey !== previousAccountKey.current || completed)) {
      refreshRef.current();
    }
    previousAccountKey.current = accountKey;
    previousLinks.current = new Map(view.links.map((link) => [link.sandbox_id, link.status]));
  }, [view.status, view.account?.user_id, view.links]);

  const capacity = devices?.capacity;
  const eligible = view.status === "signed_in" || view.status === "disconnect_pending";

  return (
    <section
      aria-label="T3 Connect devices"
      className="rounded-xl border border-hairline bg-surface-soft p-3 sm:p-4 space-y-3 text-xs min-w-0"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-ink">T3 Connect devices</h2>
          <p className="text-muted">
            Account-wide hosts across all Modal Profiles and external machines
          </p>
          <p className="text-[11px] text-muted">
            {devices ? `Last updated ${formatDate(devices.fetched_at)}` : "Not refreshed yet"}
          </p>
        </div>
        <button
          type="button"
          disabled={loading || busy || !eligible}
          onClick={onRefresh}
          className="inline-flex items-center gap-1.5 rounded-lg border border-hairline bg-canvas hover:bg-surface-card px-3 py-1.5 font-medium text-ink transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin text-primary" : ""}`} />
          <span>{loading ? "Refreshing..." : "Refresh"}</span>
        </button>
      </div>

      {view.status === "signed_out" ? (
        <p className="text-muted">Sign in to T3 Connect to view registered devices.</p>
      ) : view.status === "reauth_required" ? (
        <p role="status" className="text-warning">
          Re-login is required to load or remove devices.
        </p>
      ) : (
        <>
          <dl className="grid grid-cols-1 gap-2 rounded-lg border border-hairline bg-canvas p-2.5 sm:grid-cols-3">
            <div>
              <dt className="text-muted">Registered hosts</dt>
              <dd className="mt-0.5 font-mono font-semibold text-ink">
                {capacity ? capacity.registered_count : "—"}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Occupied slots</dt>
              <dd className="mt-0.5 font-mono font-semibold text-ink">
                {capacity && capacity.occupied_slots !== null ? capacity.occupied_slots : "Unknown"}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Account limit</dt>
              <dd className="mt-0.5 font-mono font-semibold text-ink">
                {capacity?.limit_known && capacity.max_slots !== null
                  ? `${capacity.max_slots} ${capacity.max_slots === 1 ? "host" : "hosts"} (${planLabel(capacity.plan)})`
                  : "Unknown"}
              </dd>
            </div>
          </dl>

          <p className="text-[11px] text-muted">
            {capacity?.note ??
              "Registered hosts can differ from active tunnel allocations after tunnel release or teardown; occupied tunnel slots are reported as unknown."}
          </p>

          {error && (
            <p role="alert" className="text-error">
              {error}
            </p>
          )}
          {loading && !devices && (
            <p role="status" className="text-muted">
              Loading devices…
            </p>
          )}
          {devices && devices.devices.length === 0 && (
            <p className="text-muted">No registered devices.</p>
          )}

          {devices && devices.devices.length > 0 && (
            <div className="space-y-2">
              {devices.devices.map((device) => {
                const isRemoving = removing.includes(device.environment_id);
                const removalError = removalErrors[device.environment_id];
                const isFactory = device.source === "factory_sandbox";

                return (
                  <article
                    key={device.environment_id}
                    className="min-w-0 rounded-lg border border-hairline bg-canvas p-3 space-y-2"
                  >
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-ink break-words">{device.name}</span>
                          <span
                            className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                              isFactory
                                ? "border-primary/25 bg-primary/10 text-primary-active"
                                : "border-hairline bg-surface-soft text-muted"
                            }`}
                          >
                            {isFactory ? "Factory sandbox" : "External host"}
                          </span>
                        </div>
                        <code className="block break-all font-mono text-[11px] text-muted">
                          {device.environment_id}
                        </code>
                        <p className="text-[11px] text-muted break-words">
                          Linked {device.linked_at ? formatDate(device.linked_at) : "date unknown"}
                          {isFactory
                            ? ` · ${device.profile ?? "Profile unknown"} · ${device.sandbox_id ?? "Sandbox unknown"}${
                                device.link_status &&
                                ["linking", "unlinking"].includes(device.link_status)
                                  ? ` · ${device.link_status}`
                                  : ""
                              }`
                            : ""}
                        </p>
                      </div>

                      <button
                        type="button"
                        disabled={busy || isRemoving}
                        onClick={() => onRemove(device)}
                        className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg border border-error/25 bg-error/10 hover:bg-error/20 px-2.5 py-1.5 text-xs font-medium text-error transition-colors disabled:opacity-50"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        <span>{isRemoving ? "Removing…" : "Remove from T3 Connect"}</span>
                      </button>
                    </div>

                    {removalError && (
                      <div
                        role="alert"
                        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-error/30 bg-error/10 px-2.5 py-1.5 text-[11px] text-error"
                      >
                        <span className="break-words">{removalError}</span>
                        <button
                          type="button"
                          disabled={busy || isRemoving}
                          onClick={() => onRemove(device, { skipConfirm: true })}
                          className="shrink-0 font-medium underline disabled:opacity-50"
                        >
                          Retry
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}
    </section>
  );
}
