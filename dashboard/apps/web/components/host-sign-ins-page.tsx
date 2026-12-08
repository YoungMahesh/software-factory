"use client";

import { useEffect, useState } from "react";
import { useHostSignIns } from "@/hooks/use-dashboard";
import {
  HOST_SIGN_IN_PROVIDERS,
  HOST_SIGN_IN_PROVIDER_LABELS,
  type HostSignInProvider,
} from "@/lib/dashboard/host-sign-ins";
import { providerLabel } from "@/lib/provider-ui";

export function HostSignInsPage() {
  const hostSignIns = useHostSignIns();
  const [provider, setProvider] = useState<HostSignInProvider>("codex");
  const [name, setName] = useState("");
  const [code, setCode] = useState<Record<string, string>>({});

  useEffect(() => hostSignIns.start(), [hostSignIns]);

  async function submitCreate() {
    const ok = await hostSignIns.create(provider, name);
    if (ok) setName("");
  }

  return <div className="space-y-5">
    <section className="rounded-xl border border-hairline bg-surface-soft p-4 sm:p-5 space-y-3">
      <h2 className="text-xl font-semibold">Factory Host Sign-ins</h2>
      <p className="text-sm text-muted">Named Codex and Claude sign-ins used by Factory Host automations. Credentials stay on this host.</p>
      <form className="flex flex-wrap gap-2" onSubmit={(event) => { event.preventDefault(); void submitCreate(); }}>
        <label className="sr-only" htmlFor="host-provider">Provider</label>
        <select id="host-provider" value={provider} onChange={(event) => setProvider(event.target.value as HostSignInProvider)} className="rounded-lg border border-hairline bg-canvas px-3 py-2 text-sm">
          {HOST_SIGN_IN_PROVIDERS.map((p) => (
            <option key={p} value={p}>{HOST_SIGN_IN_PROVIDER_LABELS[p]}</option>
          ))}
        </select>
        <label className="sr-only" htmlFor="host-name">Sign-in name</label>
        <input id="host-name" value={name} onChange={(event) => setName(event.target.value)} maxLength={80} placeholder="Name this sign-in" className="min-w-48 flex-1 rounded-lg border border-hairline bg-canvas px-3 py-2 text-sm" />
        <button disabled={!name.trim() || hostSignIns.busyId !== null} className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-on-primary disabled:opacity-50">Add sign-in</button>
      </form>
    </section>
    {hostSignIns.error && <p role="alert" className="rounded-lg border border-error p-3 text-error break-words">{hostSignIns.error}</p>}
    {hostSignIns.rows.length === 0 && <p role="status" className="text-sm text-muted">No Factory Host sign-ins yet.</p>}
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
      {hostSignIns.rows.map((row) => {
        const attempt = row.attempt;
        const pending = attempt && ["starting", "pending", "saving"].includes(attempt.status);
        return <article key={row.id} className="rounded-xl border border-hairline bg-surface-card p-4 space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="font-semibold">{row.name}</h3>
              <p className="text-xs text-muted">{HOST_SIGN_IN_PROVIDER_LABELS[row.provider] ?? providerLabel(row.provider)} · Factory Host</p>
            </div>
            <span className={`rounded-full px-2 py-1 text-xs ${row.ready ? "bg-success/10 text-success" : "bg-surface-soft text-muted"}`}>{row.ready ? "Ready" : "Not ready"}</span>
          </div>
          <p className="text-sm text-muted">{row.account || row.detail || "Not signed in"}{row.busy ? " · In use" : ""}</p>
          {attempt && <div className="rounded-lg bg-surface-soft p-3 space-y-2 text-sm">
            <p>{attempt.detail || `Login ${attempt.status}`}</p>
            {attempt.verification_url && <a className="text-primary-active underline" href={attempt.verification_url} target="_blank" rel="noreferrer">Open Codex verification</a>}
            {attempt.user_code && <p className="font-mono text-lg font-semibold tracking-wider">{attempt.user_code}</p>}
            {attempt.authorization_url && <>
              <a className="text-primary-active underline" href={attempt.authorization_url} target="_blank" rel="noreferrer">Authorize Claude</a>
              <div className="flex gap-2">
                <input aria-label={`Claude code for ${row.name}`} value={code[row.id] || ""} onChange={(event) => setCode((values) => ({ ...values, [row.id]: event.target.value }))} placeholder="Paste code#state" className="min-w-0 flex-1 rounded-lg border border-hairline bg-canvas px-2 py-1.5" />
                <button type="button" disabled={!code[row.id]?.trim() || hostSignIns.busyId !== null} onClick={() => void hostSignIns.submitClaudeCode(row.id, code[row.id] || "").then((ok) => { if (ok) setCode((values) => ({ ...values, [row.id]: "" })); })} className="rounded-lg border border-hairline px-3 py-1.5 disabled:opacity-50">Submit</button>
              </div>
            </>}
          </div>}
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={!!pending || row.busy || hostSignIns.busyId !== null} onClick={() => void hostSignIns.startLogin(row.id)} className="rounded-lg border border-hairline px-3 py-1.5 text-sm disabled:opacity-50">{row.ready ? "Re-login" : "Login"}</button>
            {pending && <button type="button" disabled={hostSignIns.busyId !== null} onClick={() => void hostSignIns.cancelLogin(row.id)} className="rounded-lg border border-hairline px-3 py-1.5 text-sm">Cancel</button>}
            <button type="button" disabled={row.busy || !!pending || hostSignIns.busyId !== null} onClick={() => void hostSignIns.remove(row.id)} className="ml-auto rounded-lg border border-hairline px-3 py-1.5 text-sm text-error disabled:opacity-50">Remove</button>
          </div>
        </article>;
      })}
    </div>
  </div>;
}
