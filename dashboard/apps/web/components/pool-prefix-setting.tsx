"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { useHostConfig } from "@/hooks/use-dashboard";

const field =
  "w-full bg-canvas border border-hairline focus:border-primary rounded-lg px-3 py-2.5 sm:py-2 text-base sm:text-sm font-mono text-ink focus:outline-none disabled:opacity-60";
const button =
  "inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-sm font-semibold transition-colors disabled:opacity-50";

/** The part of a Pool View this needs, so every provider's pool fits. */
interface PoolRows {
  profiles: { saved_login: boolean; state: string }[];
}

// A Profile in these states holds nothing and was never claimed; anything else means the pool is in use (ADR 0130, decision 9).
const EMPTY_STATES = new Set(["available", "not created"]);

/** Whether a Sign-in or a hold exists in this pool, which makes its prefix read-only. `null` while the pool is unknown. */
export function poolHasSignIns(pool: PoolRows | null): boolean | null {
  if (!pool) return null;
  return pool.profiles.some((row) => row.saved_login || !EMPTY_STATES.has(row.state));
}

/**
 * The Sign-in Pool's volume prefix under Settings → Providers (Advanced). It names the Modal Volumes that hold the Sign-ins, so it
 * is editable only until the first Sign-in exists. The backend enforces the same rule and checks every Modal Profile.
 */
export function PoolPrefixSetting({
  settingKey,
  pool,
}: {
  settingKey: string;
  pool: PoolRows | null;
}) {
  const hostConfig = useHostConfig();
  const item = hostConfig.item(settingKey);
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState<"save" | "remove" | null>(null);
  const [error, setError] = useState("");
  if (!item) return null;

  const hasSignIns = poolHasSignIns(pool);
  const locked = hasSignIns !== false;
  const shown = draft ?? item.value ?? "";
  const dirty = shown.trim() !== "" && shown.trim() !== (item.value ?? "");
  const removable = !locked && (item.source === "saved" || item.source === "imported");
  const id = `pool-prefix-${settingKey}`;

  async function run(action: "save" | "remove") {
    setBusy(action);
    setError("");
    const outcome = action === "save" ? await hostConfig.save(settingKey, shown.trim()) : await hostConfig.remove(settingKey);
    if (outcome.ok) setDraft(null);
    else setError(outcome.error);
    setBusy(null);
  }

  return (
    <details className="rounded-lg border border-hairline bg-canvas p-3 text-sm" id={`${id}-advanced`}>
      <summary className="cursor-pointer font-medium text-ink">Advanced</summary>
      <div className="mt-3 space-y-2">
        <label htmlFor={id} className="block text-sm font-semibold text-ink">
          Volume prefix
        </label>
        <p className="text-xs text-muted">
          The Modal Volumes that hold these Sign-ins are named <code>{`<prefix>`}-a</code>, <code>-b</code> and{" "}
          <code>-c</code>. Change it only before the first Sign-in exists.
        </p>
        <input
          id={id}
          className={field}
          value={shown}
          disabled={locked || busy !== null}
          spellCheck={false}
          autoComplete="off"
          onChange={(e) => setDraft(e.target.value)}
        />
        {hasSignIns === null && <p className="text-xs text-muted">Checking for existing Sign-ins…</p>}
        {hasSignIns === true && (
          <p id={`${id}-locked`} role="note" className="text-xs text-muted">
            Read-only: a Sign-in already exists under this prefix, and changing it would orphan the Modal Volumes that
            hold it.
          </p>
        )}
        {!locked && (
          <div className="flex flex-col sm:flex-row sm:items-center gap-2">
            <button
              type="button"
              id={`${id}-save`}
              className={`${button} bg-primary hover:bg-primary-active text-on-primary`}
              disabled={busy !== null || !dirty}
              onClick={() => void run("save")}
            >
              {busy === "save" && <Loader2 className="w-4 h-4 animate-spin" />}
              {busy === "save" ? "Saving…" : "Save"}
            </button>
            {removable && (
              <button
                type="button"
                id={`${id}-remove`}
                className={`${button} bg-surface-card border border-hairline text-ink hover:bg-canvas`}
                disabled={busy !== null}
                onClick={() => void run("remove")}
              >
                {busy === "remove" ? "Resetting…" : "Use the default"}
              </button>
            )}
          </div>
        )}
        {error && (
          <p role="alert" className="text-xs text-error break-words">
            {error}
          </p>
        )}
      </div>
    </details>
  );
}
