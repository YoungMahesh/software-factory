"use client";

import { useState, type FormEvent } from "react";
import { RefreshCw } from "lucide-react";
import type { DeviceSignIn, DeviceSignInAttempt, DeviceSignInHost } from "@dashboard/types";
import { useDeviceSignIns } from "@/hooks/use-device-sign-ins";

const STATUS_LABEL: Record<DeviceSignIn["status"], string> = {
  connecting: "Connecting", waiting_for_approval: "Waiting for device approval", ready: "Online",
  offline: "Offline", reauth_required: "T3 Connect authorization needed", unsupported: "Unsupported device",
  error: "Connection error", removed: "Removed from Factory",
};

function externalLink(raw: string | null): string | undefined {
  if (!raw) return undefined;
  try {
    const url = new URL(raw);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : undefined;
  } catch { return undefined; }
}

function CallbackForm({ deviceId, attempt, disabled, complete }: {
  deviceId: string; attempt: DeviceSignInAttempt; disabled: boolean;
  complete: (attemptId: string, callback: string) => void;
}) {
  const [callbackUrl, setCallbackUrl] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (disabled || !callbackUrl.trim()) return;
    complete(attempt.id, callbackUrl.trim());
    setCallbackUrl("");
  };
  return <form onSubmit={submit} className="space-y-2">
    <label className="block text-sm" htmlFor={`callback-${deviceId}`}>Authorization callback URL</label>
    <input id={`callback-${deviceId}`} type="url" required disabled={disabled} value={callbackUrl} onChange={(event) => setCallbackUrl(event.target.value)} placeholder="Paste the final localhost callback URL" className="min-h-11 w-full rounded-lg border border-hairline bg-canvas px-3 text-sm" />
    <p className="text-xs text-muted">If the browser could not return the callback, paste its final URL here. It goes to the same device and is not saved.</p>
    <button type="submit" disabled={!callbackUrl.trim() || disabled} className="min-h-10 w-full rounded-lg bg-primary px-3 text-sm font-medium text-white disabled:opacity-50 sm:w-auto">Submit callback</button>
  </form>;
}

export function DeviceSignInCard({ device, busy, onAction }: {
  device: DeviceSignIn;
  busy?: string;
  onAction: (action: "refresh" | "login" | "complete" | "cancel" | "signOut" | "remove", ...args: string[]) => void;
}) {
  const [instanceId, setInstanceId] = useState("");
  const [confirm, setConfirm] = useState<"replace" | "signout" | "remove" | null>(null);
  const instance = instanceId
    ? device.instances.find((item) => item.instance_id === instanceId) ?? null
    : device.instances.find((item) => item.managed) ?? device.instances[0] ?? null;
  const waiting = device.attempt && ["starting", "waiting", "verifying", "cancelling"].includes(device.attempt.phase);
  const pendingAttempt = Boolean(device.attempt && waiting);
  const pending = Boolean(busy);
  const runnable = device.status === "ready" && !pending;
  const requestConfirmation = (action: "replace" | "signout" | "remove") => {
    if (instance) setInstanceId(instance.instance_id);
    setConfirm(action);
  };
  const accessUrl = externalLink(device.access_url);
  const authorizationUrl = pendingAttempt ? externalLink(device.attempt?.authorization_url ?? null) : undefined;

  return <article className="rounded-xl border border-hairline bg-surface-soft p-4 sm:p-5 space-y-4" aria-label={`Device ${device.name}`}>
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <h3 className="font-semibold break-words">{device.name}</h3>
        <p className="text-xs text-muted break-all">T3 Connect · {device.environment_id}</p>
        <p className={`mt-1 text-sm ${device.status === "error" || device.status === "offline" ? "text-warning" : "text-muted"}`} role="status">{STATUS_LABEL[device.status]}</p>
      </div>
      {device.status !== "removed" && <button type="button" disabled={pending} onClick={() => onAction("refresh")} className="inline-flex min-h-10 w-full items-center justify-center gap-2 rounded-lg border border-hairline bg-canvas px-3 text-sm sm:w-auto">
        <RefreshCw className={`h-4 w-4 ${busy === "refresh" ? "animate-spin" : ""}`} /> Refresh device
      </button>}
    </div>

    {device.status === "waiting_for_approval" && <div className="rounded-lg border border-warning/40 bg-warning/5 p-3 text-sm">
      <p>Using an already trusted T3 connection, select this device and open <strong>Settings → Sharing &amp; access</strong>. Check that the codes match before approving Factory.</p>
      {device.approval_code && <p className="mt-1 font-mono">Approval code: {device.approval_code}</p>}
    </div>}
    {device.status === "offline" && <p className="text-sm text-muted">Bring this device online to sign in. Login requests are never queued while it is offline.</p>}
    {device.error && <p role="alert" className="rounded-lg border border-error/40 bg-error/5 p-3 text-sm text-error">{device.error}</p>}
    {accessUrl && <a href={accessUrl} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center text-sm text-primary-active underline">Open this device’s Sharing &amp; access</a>}

    {device.status === "removed" ? <div className="rounded-lg border border-warning/40 bg-warning/5 p-3 text-sm space-y-2">
      <p>Factory management access was erased. The Codex sign-in remains on this device.</p>
      {device.revocation_status === "unverified" && <p>Target-side T3 authorization revocation is unverified. If you want to revoke it, open T3 Code’s <strong>Sharing &amp; access</strong> on this device and remove Factory there. This does not sign Codex out.</p>}
    </div> : <>
      {device.instances.length > 0 && <div className="space-y-2">
        <label className="block text-sm font-medium" htmlFor={`device-instance-${device.id}`}>Managed Codex instance</label>
        <select id={`device-instance-${device.id}`} value={instance?.instance_id ?? ""} disabled={pending || confirm !== null || pendingAttempt} onChange={(event) => setInstanceId(event.target.value)} className="min-h-11 w-full rounded-lg border border-hairline bg-canvas px-3 text-sm">
          {device.instances.map((item) => <option key={item.instance_id} value={item.instance_id}>
            {item.name}{item.managed ? " · managed" : " · manual configuration (unsupported)"}{item.account ? ` · ${item.account}` : ""}
          </option>)}
        </select>
        {instance?.account && <p className="text-xs text-muted">Account: {instance.account}</p>}
        {instance && !instance.managed && <p className="text-sm text-warning">Manual Codex CLI configurations cannot be managed here. Choose a managed instance; this manual configuration will not be changed.</p>}
      </div>}
      {device.status === "unsupported" && <p className="text-sm text-warning">This device does not expose a managed Codex instance.</p>}

      {device.attempt && <div className="space-y-2 rounded-lg border border-hairline bg-canvas p-3">
        <p className="text-sm font-medium">Sign-in {device.attempt.phase} · {device.instances.find((item) => item.instance_id === device.attempt?.instance_id)?.name ?? device.attempt.instance_id}</p>
        {device.attempt.error && <p role="alert" className="text-sm text-error">{device.attempt.error}</p>}
        {authorizationUrl && <a href={authorizationUrl} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center text-sm text-primary-active underline">Open Codex authorization</a>}
        {pendingAttempt && device.attempt.phase !== "cancelling" && <CallbackForm key={device.attempt.id} deviceId={device.id} attempt={device.attempt} disabled={!runnable} complete={(attemptId, callback) => onAction("complete", attemptId, callback)} />}
        {pendingAttempt && <button type="button" disabled={pending} onClick={() => onAction("cancel", device.attempt!.id)} className="min-h-10 w-full rounded-lg border border-hairline px-3 text-sm sm:w-auto">Cancel sign-in</button>}
        {["expired", "interrupted", "failed", "cancelled"].includes(device.attempt.phase) && <p className="text-sm text-muted">This attempt did not confirm a sign-in. Check the device connection, then explicitly retry.</p>}
      </div>}

      {instance?.managed && <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
        {instance.signed_in ? <button type="button" disabled={!runnable || pendingAttempt} onClick={() => requestConfirmation("replace")} className="min-h-10 rounded-lg bg-primary px-3 text-sm font-medium text-white disabled:opacity-50">Replace sign-in</button> : <button type="button" disabled={!runnable || pendingAttempt} onClick={() => onAction("login", instance.instance_id)} className="min-h-10 rounded-lg bg-primary px-3 text-sm font-medium text-white disabled:opacity-50">{busy === "login" ? "Starting sign-in…" : "Sign in to Codex"}</button>}
        {instance.signed_in && <button type="button" disabled={!runnable || pendingAttempt} onClick={() => requestConfirmation("signout")} className="min-h-10 rounded-lg border border-hairline px-3 text-sm disabled:opacity-50">Sign out of Codex</button>}
      </div>}
      <button type="button" disabled={pending} onClick={() => requestConfirmation("remove")} className="min-h-10 w-full rounded-lg border border-hairline px-3 text-sm disabled:opacity-50 sm:w-auto">Remove from Factory</button>
      {instance?.managed && instance.signed_in && confirm === "replace" && <div role="alertdialog" aria-labelledby={`replace-title-${device.id}`} className="rounded-lg border border-warning/40 bg-warning/5 p-3 space-y-2">
        <h4 id={`replace-title-${device.id}`} className="font-medium">Replace this device’s Codex sign-in?</h4><p className="text-sm">This can interrupt work using the current sign-in. Factory will start replacement only after you confirm.</p>
        <div className="flex flex-wrap gap-2"><button type="button" disabled={pending} onClick={() => { setConfirm(null); onAction("login", instance.instance_id, "replace"); }} className="min-h-10 rounded-lg bg-primary px-3 text-sm text-white">Confirm replacement</button><button type="button" onClick={() => setConfirm(null)} className="min-h-10 rounded-lg border border-hairline px-3 text-sm">Keep current sign-in</button></div>
      </div>}
      {confirm === "signout" && <div role="alertdialog" aria-labelledby={`signout-title-${device.id}`} className="rounded-lg border border-warning/40 bg-warning/5 p-3 space-y-2">
        <h4 id={`signout-title-${device.id}`} className="font-medium">Sign out of managed Codex?</h4><p className="text-sm">This removes the selected managed Codex sign-in from this device.</p><div className="flex flex-wrap gap-2"><button type="button" disabled={pending} onClick={() => { setConfirm(null); if (instance) onAction("signOut", instance.instance_id); }} className="min-h-10 rounded-lg bg-primary px-3 text-sm text-white">Confirm sign out</button><button type="button" onClick={() => setConfirm(null)} className="min-h-10 rounded-lg border border-hairline px-3 text-sm">Cancel</button></div>
      </div>}
      {confirm === "remove" && <div role="alertdialog" aria-labelledby={`remove-title-${device.id}`} className="rounded-lg border border-warning/40 bg-warning/5 p-3 space-y-2">
        <h4 id={`remove-title-${device.id}`} className="font-medium">Remove Factory management?</h4><p className="text-sm">Factory will erase its access. The Codex sign-in and T3 connection remain on the device; target-side revocation must be handled separately.</p><div className="flex flex-wrap gap-2"><button type="button" disabled={pending} onClick={() => { setConfirm(null); onAction("remove"); }} className="min-h-10 rounded-lg bg-primary px-3 text-sm text-white">Confirm removal</button><button type="button" onClick={() => setConfirm(null)} className="min-h-10 rounded-lg border border-hairline px-3 text-sm">Keep device</button></div>
      </div>}
    </>}
  </article>;
}

function HostChoice({ host, busy, onEnroll }: { host: DeviceSignInHost; busy: boolean; onEnroll: () => void }) {
  return <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-hairline bg-canvas p-3 sm:flex-row sm:items-center sm:justify-between">
    <div className="min-w-0"><p className="font-medium break-words">{host.name}</p><p className="break-all font-mono text-xs text-muted">{host.environment_id}</p></div>
    <button type="button" disabled={busy} onClick={onEnroll} className="min-h-10 shrink-0 rounded-lg border border-hairline px-3 text-sm disabled:opacity-50">{busy ? "Connecting…" : "Connect device"}</button>
  </div>;
}

export function DeviceSignInsSection() {
  const state = useDeviceSignIns();
  const hostIds = new Set(state.devices.filter((device) => device.status !== "removed").map((device) => device.environment_id));
  const availableHosts = state.hosts?.filter((host) => !hostIds.has(host.environment_id)) ?? [];
  const action = (id: string) => (name: "refresh" | "login" | "complete" | "cancel" | "signOut" | "remove", ...args: string[]) => {
    switch (name) {
      case "refresh": void state.refresh(id); break;
      case "login": void state.login(id, args[0], args[1] === "replace"); break;
      case "complete": void state.complete(id, args[0], args[1]); break;
      case "cancel": void state.cancel(id, args[0]); break;
      case "signOut": void state.signOut(id, args[0]); break;
      case "remove": void state.remove(id); break;
    }
  };

  return <section aria-labelledby="device-sign-ins-title" className="rounded-xl border border-hairline bg-surface-card p-4 sm:p-5 space-y-4">
    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
      <div><h2 id="device-sign-ins-title" className="text-lg font-semibold">Device Sign-ins</h2><p className="mt-1 max-w-3xl text-sm text-muted">Manage a device-local Codex sign-in through T3 Connect. Credentials stay on the selected T3 Code device. This native flow supports T3 only and does not offer Fast or Ultrafast modes. Connecting a device does not enable agent linking.</p></div>
      <button type="button" disabled={state.discovering} onClick={() => void state.discover()} className="min-h-10 w-full shrink-0 rounded-lg border border-hairline bg-canvas px-3 text-sm sm:w-auto">{state.discovering ? "Finding devices…" : "Find T3 Connect devices"}</button>
    </div>
    {state.error && <p role="alert" className="rounded-lg border border-error/40 bg-error/5 p-3 text-sm text-error">{state.error}</p>}
    {state.hosts && <div className="space-y-2"><h3 className="text-sm font-medium">Available T3 Code devices</h3>
      {availableHosts.length ? availableHosts.map((host) => <HostChoice key={host.environment_id} host={host} busy={Boolean(state.enrolling[host.environment_id])} onEnroll={() => void state.enroll(host)} />) : <p className="text-sm text-muted">No unconnected T3 Code devices were found.</p>}
    </div>}
    <div className="space-y-3">
      {state.loading && !state.devices.length ? <p role="status" className="text-sm text-muted">Loading device sign-ins…</p> : null}
      {!state.loading && !state.devices.length && <p className="text-sm text-muted">No devices are connected for Codex sign-in management.</p>}
      {state.devices.map((device) => <DeviceSignInCard key={device.id} device={device} busy={state.busy[device.id]} onAction={action(device.id)} />)}
    </div>
  </section>;
}
