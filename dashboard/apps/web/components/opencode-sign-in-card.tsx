"use client";

import { useState } from "react";
import type { OpenCodeSignIn } from "@dashboard/types";
import { formatDate } from "@/lib/format";

/** The action in flight, so each button can say what it is doing. */
export type OpenCodePending = "save" | "check" | "remove" | null;
const button = "rounded-lg border border-hairline px-3 py-2 text-sm disabled:opacity-50 hover:bg-surface-card";

function statusLabel({ status, imported }: OpenCodeSignIn): string {
  if (status === "signed_in") return "Signed in";
  if (status === "sign_in_required") return "Sign-in required";
  return imported ? "Imported from the factory environment; not checked yet" : "Not checked yet";
}

function Moment({ iso }: { iso: string | null }) {
  return iso ? <time dateTime={iso}>{formatDate(iso)}</time> : <>Never</>;
}

export function OpenCodeSignInCard({ signIn, pending, onCheck, onRemove }: {
  signIn: OpenCodeSignIn; pending: OpenCodePending; onCheck: () => void; onRemove: () => void;
}) {
  const [removing, setRemoving] = useState(false);
  const busy = pending !== null;

  return <section className="min-w-0 space-y-4 rounded-xl border border-hairline bg-surface-soft p-4" aria-label="OpenCode Sign-in status">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <h3 className="font-semibold">OpenCode Go API key</h3>
      <span className={`text-sm ${signIn.status === "signed_in" ? "text-success" : signIn.status === "sign_in_required" ? "text-error" : "text-muted"}`}>{statusLabel(signIn)}</span>
    </div>
    {signIn.detail && <p className="break-words text-sm text-error">{signIn.detail}</p>}
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
      <dt className="text-muted">Key</dt><dd className="break-all font-mono">{signIn.key_hint}</dd>
      <dt className="text-muted">Source</dt><dd>{signIn.imported ? "Factory environment (imported)" : "Saved in the dashboard"}</dd>
      <dt className="text-muted">Last checked</dt><dd><Moment iso={signIn.checked_at} /></dd>
      <dt className="text-muted">Updated</dt><dd><Moment iso={signIn.updated_at} /></dd>
    </dl>
    <div className="flex flex-wrap gap-2">
      <button className={button} disabled={busy} type="button" onClick={onCheck}>{pending === "check" ? "Checking…" : "Check again"}</button>
      <button className={button} disabled={busy} type="button" onClick={() => setRemoving(true)}>Remove sign-in</button>
    </div>
    {removing && <div className="space-y-2 rounded-lg border border-hairline p-3">
      <p className="text-sm">Remove this sign-in from Factory? New launches and host operations will stop using it. The key is not revoked at OpenCode.</p>
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy} type="button" onClick={onRemove}>{pending === "remove" ? "Removing…" : "Remove from Factory"}</button>
        <button className={button} type="button" onClick={() => setRemoving(false)}>Keep sign-in</button>
      </div>
    </div>}
  </section>;
}
