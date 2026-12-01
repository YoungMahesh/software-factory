import type { OpenCodeSignInView } from "@dashboard/types";
import { OpenCodeSignInCard, type OpenCodePending } from "@/components/opencode-sign-in-card";
import { OPENCODE_CONSOLE_URL } from "@/lib/opencode-sign-in";

/** What the OpenCode tab shows. The page owns the state; `view` is null until the first load answers. */
export function OpenCodeSignInPanel({ view, error, pending, keyValue, onKeyChange, onSave, onCheck, onRemove }: {
  view: OpenCodeSignInView | null; error: string; pending: OpenCodePending; keyValue: string;
  onKeyChange: (value: string) => void; onSave: () => void; onCheck: () => void; onRemove: () => void;
}) {
  const signIn = view?.sign_in ?? null;
  return <div className="space-y-5">
    <section className="space-y-3 rounded-xl border border-hairline bg-surface-soft p-4 sm:p-5">
      <h2 className="text-xl font-semibold">OpenCode Sign-in</h2>
      <p className="text-sm text-muted">Save the OpenCode Go API key that new T3 sandboxes and Factory operations use across all Modal Profiles.</p>
      <a className="inline-block text-sm text-primary-active underline" href={OPENCODE_CONSOLE_URL} target="_blank" rel="noreferrer">Get an API key from the OpenCode console</a>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); onSave(); }}>
        <label htmlFor="opencode-key" className="flex-1 min-w-0 text-sm">OpenCode Go API key
          <input id="opencode-key" className="mt-1 block w-full min-w-0 rounded-lg border border-hairline bg-canvas px-3 py-2 text-base sm:text-sm" type="password" value={keyValue} maxLength={512} autoComplete="off" spellCheck={false} required onChange={(event) => onKeyChange(event.target.value)} />
        </label>
        <button className="rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-on-primary disabled:opacity-50" disabled={pending !== null || !keyValue.trim()} type="submit">
          {pending === "save" ? "Saving…" : signIn ? "Replace sign-in" : "Save sign-in"}
        </button>
      </form>
      <p className="text-xs text-muted">The key is verified with OpenCode before it is saved and is never shown again.</p>
    </section>
    {error && <p role="alert" className="break-words rounded-lg border border-error p-3 text-error">{error}</p>}
    {!view && !error && <p role="status" className="text-muted">Loading OpenCode Sign-in…</p>}
    {view && !signIn && <p className="text-muted">No OpenCode sign-in saved. Paste an OpenCode Go API key to begin.</p>}
    {signIn && <OpenCodeSignInCard signIn={signIn} pending={pending} onCheck={onCheck} onRemove={onRemove} />}
  </div>;
}
