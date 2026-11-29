"use client";

import { safeT3ConnectMessage, type T3ConnectView } from "@/lib/t3-connect";

export function T3ConnectAccountControls({
  view, busy, onLogin, onCancel, onDisconnect, loadError,
}: {
  view: T3ConnectView;
  busy: boolean;
  onLogin: () => void;
  onCancel: () => void;
  onDisconnect: () => void;
  loadError?: string | null;
}) {
  const attempt = view.attempt;
  return (
    <section aria-label="T3 Connect account" className="rounded-xl border border-hairline bg-surface-soft p-3 space-y-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="font-semibold text-ink">T3 Connect account</h4>
          <p className="text-muted" role="status">
            {loadError ? "Unable to load account status" : view.status === "signed_in" ? `Connected${view.account?.email ? ` as ${view.account.email}` : ""}` :
              view.status === "disconnect_pending" ? "Disconnect pending · managed sandbox links are being removed" :
              view.status === "reauth_required" ? "Re-login required to restore account access or finish cleanup" : "Not signed in"}
          </p>
        </div>
        {view.status === "signed_in" ? (
          <div className="flex items-center gap-2">
            <button type="button" disabled={busy} onClick={onLogin} aria-label="Re-login to the same T3 Connect account" className="rounded-lg border border-hairline px-3 py-1.5 text-ink disabled:opacity-50">Re-login</button>
            <button type="button" disabled={busy} onClick={onDisconnect} className="rounded-lg border border-hairline px-3 py-1.5 text-ink disabled:opacity-50">Disconnect</button>
          </div>
        ) : (
          <button type="button" disabled={busy || view.status === "disconnect_pending"} onClick={onLogin} className="rounded-lg border border-primary/30 bg-primary/10 px-3 py-1.5 font-medium text-primary-active disabled:opacity-50">
            {view.status === "reauth_required" ? "Re-login" : attempt?.status === "pending" ? "Resume sign-in" : "Sign in"}
          </button>
        )}
      </div>
      {loadError && <p role="alert" className="text-error">{safeT3ConnectMessage(loadError)}</p>}
      {view.status === "disconnect_pending" && <p className="text-warning">Linking is paused until cleanup completes.</p>}
      {attempt?.status === "pending" && (
        <div className="rounded-lg border border-hairline bg-canvas p-2 space-y-1.5">
          <p className="font-medium text-ink">Finish sign-in on another device</p>
          {attempt.verification_url && <a className="break-all text-primary underline" href={attempt.verification_url} target="_blank" rel="noreferrer">Open verification page</a>}
          {attempt.user_code && <p>Code: <code className="select-all font-mono font-semibold text-ink">{attempt.user_code}</code></p>}
          {attempt.expires_at && <p className="text-muted">Expires {new Date(attempt.expires_at).toLocaleString()}</p>}
          <button type="button" disabled={busy} onClick={onCancel} className="rounded-md border border-hairline px-2 py-1 text-ink disabled:opacity-50">Cancel sign-in</button>
        </div>
      )}
      {attempt?.status === "error" && attempt.error && <p role="alert" className="text-error">{safeT3ConnectMessage(attempt.error)}</p>}
      {attempt?.status === "expired" && <p role="status" className="text-warning">Sign-in expired. Start sign-in again.</p>}
    </section>
  );
}

export function T3ConnectSandboxControl({
  sandboxId, status, desired, disabled, onChange, message,
}: {
  sandboxId: string;
  status: string;
  desired: boolean;
  disabled: boolean;
  onChange: (enabled: boolean) => void;
  message?: string | null;
}) {
  const label = status === "linked" ? "Linked" : status === "linking" ? "Linking" : status === "unlinking" ? "Unlinking" : status === "capacity" ? "Capacity limit" : status === "error" ? "Link error" : "Not linked";
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-hairline bg-canvas px-3 py-2 text-xs">
      <div className="min-w-0"><span className="font-medium text-ink">T3 Connect</span><span className="ml-2 text-muted" role="status">{label}</span>{message && <span className="mt-0.5 block break-words text-warning">{safeT3ConnectMessage(message)}</span>}</div>
      <button type="button" role="switch" aria-label={`Link ${sandboxId} to T3 Connect`}
        aria-checked={desired} disabled={disabled} onClick={() => onChange(!desired)}
        className={`relative inline-flex h-6 w-10 shrink-0 items-center rounded-full border transition-colors disabled:opacity-50 ${desired ? "border-primary bg-primary" : "border-hairline bg-surface-card"}`}>
        <span className={`h-4 w-4 rounded-full bg-canvas shadow-sm transition-transform ${desired ? "translate-x-4" : "translate-x-1"}`} />
      </button>
    </div>
  );
}
