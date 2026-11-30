"use client";

import { useState } from "react";
import type { AntigravityAccount } from "@dashboard/types";

export type AntigravityAction = (path: string, body?: Record<string, string>, method?: string) => Promise<boolean>;
const field = "w-full min-w-0 rounded-lg border border-hairline bg-canvas px-3 py-2 text-base sm:text-sm";
const button = "rounded-lg border border-hairline px-3 py-2 text-sm disabled:opacity-50 hover:bg-surface-card";

export function AntigravityAccountCard({ account, busy, now, act }: {
  account: AntigravityAccount; busy: boolean; now: number; act: AntigravityAction;
}) {
  const [code, setCode] = useState("");
  const [name, setName] = useState(account.name);
  const [renaming, setRenaming] = useState(false);
  const [removing, setRemoving] = useState(false);
  const attempt = account.attempt;
  const active = !!attempt && ["starting", "waiting", "completing"].includes(attempt.status);
  const remaining = attempt ? Math.max(0, Math.ceil(attempt.expires_at - now / 1000)) : 0;
  const prefix = `/api/antigravity-admin/${encodeURIComponent(account.id)}`;

  return <section className="min-w-0 space-y-4 rounded-xl border border-hairline bg-surface-soft p-4" aria-label={account.name}>
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0"><h3 className="break-words font-semibold">{account.name}</h3>
        {account.email && <p className="break-words text-sm text-muted">{account.email}</p>}
      </div>
      <span className={`text-sm ${account.signed_in ? "text-success" : "text-muted"}`}>
        {account.signed_in ? "Signed in" : account.sign_in_required ? "Sign-in required" : "Not signed in"}
      </span>
    </div>
    {renaming ? <form className="flex flex-wrap gap-2" onSubmit={async (event) => {
      event.preventDefault();
      if (await act(`${prefix}/rename`, { name })) setRenaming(false);
    }}>
      <input className={field} aria-label={`Name for ${account.name}`} value={name} maxLength={80} required onChange={(event) => setName(event.target.value)} />
      <button className={button} disabled={busy} type="submit">Save name</button>
      <button className={button} type="button" onClick={() => setRenaming(false)}>Cancel rename</button>
    </form> : <div className="flex flex-wrap gap-2">
      <button className={button} disabled={busy || active} type="button" onClick={() => void act(`${prefix}/login`)}>
        {account.signed_in || account.sign_in_required ? "Sign in again" : "Sign in with Google"}
      </button>
      <button className={button} disabled={busy} type="button" onClick={() => { setName(account.name); setRenaming(true); }}>Rename</button>
      <button className={button} disabled={busy} type="button" onClick={() => setRemoving(true)}>Remove</button>
    </div>}
    {removing && <div className="space-y-2 rounded-lg border border-hairline p-3">
      <p className="text-sm">Remove this account from Factory? Future launches and host operations will stop using it. Google authorization is not revoked.</p>
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy} type="button" onClick={() => void act(prefix, undefined, "DELETE")}>Remove from Factory</button>
        <button className={button} type="button" onClick={() => setRemoving(false)}>Keep account</button>
      </div>
    </div>}
    {active && <div className="space-y-3 rounded-lg border border-hairline p-3">
      <p role="status" className="text-sm">{attempt.status === "starting" ? "Preparing Google sign-in…" : attempt.status === "completing" ? "Verifying Google sign-in…" : "Waiting for your Google authorization"} · {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")} remaining</p>
      {attempt.status === "waiting" && attempt.authorization_url && <>
        <a href={attempt.authorization_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer" className="inline-block text-sm text-primary-active underline">Open Google sign-in</a>
        <form className="space-y-2" onSubmit={async (event) => {
          event.preventDefault();
          if (await act(`${prefix}/login/${attempt.id}/complete`, { code })) setCode("");
        }}>
          <label htmlFor={`agy-code-${account.id}`} className="block text-sm">Authorization code or final browser URL</label>
          <input id={`agy-code-${account.id}`} className={field} type="password" value={code} maxLength={8192} autoComplete="off" spellCheck={false} required onChange={(event) => setCode(event.target.value)} />
          <button className={button} disabled={busy || !code.trim() || remaining === 0} type="submit">Complete sign-in</button>
        </form>
      </>}
      <button className={button} disabled={busy} type="button" onClick={() => { setCode(""); void act(`${prefix}/login/${attempt.id}/cancel`); }}>Cancel login</button>
    </div>}
    {attempt?.error && <p role="alert" className="break-words text-sm text-error">{attempt.error}</p>}
    {attempt && !active && <p role="status" className="text-sm text-muted">Last login: {attempt.status}</p>}
    <p className="break-all text-xs text-muted">Provider: {account.instance_id}</p>
  </section>;
}
