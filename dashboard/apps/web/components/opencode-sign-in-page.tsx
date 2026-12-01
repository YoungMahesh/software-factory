"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { OpenCodeSignInView } from "@dashboard/types";
import type { OpenCodePending } from "@/components/opencode-sign-in-card";
import { OpenCodeSignInPanel } from "@/components/opencode-sign-in-panel";
import { checkOpenCodeSignIn, loadOpenCodeSignIn, removeOpenCodeSignIn, saveOpenCodeKey } from "@/lib/opencode-sign-in";

const POLL_MS = 15_000;
const NO_SIGN_IN: OpenCodeSignInView = { sign_in: null };

export function OpenCodeSignInPage() {
  const [view, setView] = useState<OpenCodeSignInView | null>(null);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [pending, setPending] = useState<OpenCodePending>(null);
  const [key, setKey] = useState("");
  const mounted = useRef(false);
  const actionPending = useRef(false);
  const loading = useRef(false);
  /** Bumped by every action so a poll that started earlier cannot overwrite the action's result. */
  const version = useRef(0);

  const load = useCallback(async (signal?: AbortSignal) => {
    const started = version.current;
    loading.current = true;
    try {
      const result = await loadOpenCodeSignIn(signal);
      if (mounted.current && started === version.current) { setView(result); setLoadError(""); }
    } catch (err) {
      if (mounted.current && !signal?.aborted && started === version.current) {
        setLoadError(err instanceof Error ? err.message : "OpenCode Sign-in unavailable.");
      }
    } finally {
      loading.current = false;
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    const initial = setTimeout(() => void load(controller.signal), 0);
    const polling = setInterval(() => { if (!actionPending.current && !loading.current) void load(controller.signal); }, POLL_MS);
    return () => { mounted.current = false; controller.abort(); clearTimeout(initial); clearInterval(polling); };
  }, [load]);

  /** Run one action; true when it succeeded. A null result means the sign-in was removed. */
  async function act(kind: Exclude<OpenCodePending, null>, run: () => Promise<OpenCodeSignInView | null>): Promise<boolean> {
    if (actionPending.current) return false;
    actionPending.current = true;
    version.current += 1;
    setPending(kind); setError("");
    try {
      const result = await run();
      if (mounted.current) { setView(result ?? NO_SIGN_IN); setLoadError(""); }
      return true;
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : "OpenCode Sign-in update failed.");
      return false;
    } finally {
      actionPending.current = false;
      if (mounted.current) setPending(null);
    }
  }

  return <OpenCodeSignInPanel
    view={view} error={error || loadError} pending={pending} keyValue={key} onKeyChange={setKey}
    onSave={() => { if (key.trim()) void act("save", () => saveOpenCodeKey(key)).then((saved) => { if (saved) setKey(""); }); }}
    onCheck={() => void act("check", checkOpenCodeSignIn)}
    onRemove={() => void act("remove", async () => { await removeOpenCodeSignIn(); return null; })}
  />;
}
