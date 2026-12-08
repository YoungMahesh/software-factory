"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useHostConfig } from "@/hooks/use-dashboard";
import {
  cancelContext7Login,
  loadContext7Login,
  pollContext7Login,
  startContext7Login,
  type Context7LoginView,
} from "@/lib/context7-login";
import { primaryButton, quietButton } from "./connection-fields";

/**
 * Context7 Connect (ADR 0130 amendment): a device flow registers one Factory OAuth client, the operator approves a
 * code on Context7, and the returned API key is saved as the `context7_api_key` Connection.
 */
export function Context7Connect() {
  const hostConfig = useHostConfig();
  const [view, setView] = useState<Context7LoginView | null>(null);
  const [busy, setBusy] = useState<"start" | "poll" | "cancel" | null>(null);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(false);
  const mounted = useRef(false);
  const actionPending = useRef(false);
  const pollRef = useRef<() => Promise<void>>(async () => undefined);
  const pending = view?.pending ?? null;
  const userCode = pending?.user_code;
  const interval = pending?.interval;

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const result = await loadContext7Login(signal);
      if (mounted.current) setView(result);
    } catch (err) {
      if (mounted.current && !signal?.aborted) {
        setError(err instanceof Error ? err.message : "Context7 Connect is unavailable.");
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    const initial = window.setTimeout(() => void load(controller.signal), 0);
    return () => {
      mounted.current = false;
      controller.abort();
      window.clearTimeout(initial);
    };
  }, [load]);

  async function poll() {
    if (actionPending.current) return;
    actionPending.current = true;
    setBusy("poll");
    try {
      const result = await pollContext7Login();
      if (!mounted.current) return;
      setView(result);
      setError("");
      if (result.connected) {
        setConnected(true);
        await hostConfig.load();
      }
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : "Context7 did not complete the sign-in.");
    } finally {
      actionPending.current = false;
      if (mounted.current) setBusy(null);
    }
  }

  useEffect(() => {
    pollRef.current = poll;
  });

  useEffect(() => {
    if (!userCode) return;
    const timer = window.setInterval(() => void pollRef.current(), Math.max(interval ?? 5, 2) * 1000);
    return () => window.clearInterval(timer);
  }, [userCode, interval]);

  async function start() {
    if (actionPending.current) return;
    actionPending.current = true;
    setBusy("start");
    setError("");
    setConnected(false);
    try {
      const result = await startContext7Login();
      if (!mounted.current) return;
      setView(result);
      const target = result.pending?.verification_uri_complete ?? result.pending?.verification_uri;
      if (target) window.open(target, "_blank", "noopener,noreferrer");
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : "Context7 did not start the sign-in.");
    } finally {
      actionPending.current = false;
      if (mounted.current) setBusy(null);
    }
  }

  async function cancel() {
    if (actionPending.current) return;
    actionPending.current = true;
    setBusy("cancel");
    setError("");
    try {
      const result = await cancelContext7Login();
      if (mounted.current) setView(result);
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : "Context7 did not cancel the sign-in.");
    } finally {
      actionPending.current = false;
      if (mounted.current) setBusy(null);
    }
  }

  return (
    <div className="space-y-2 rounded-lg border border-hairline p-3">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={primaryButton} disabled={busy !== null} onClick={() => void start()}>
          {busy === "start" ? "Starting…" : connected ? "Connect again" : "Connect Context7"}
        </button>
        {pending && (
          <button type="button" className={quietButton} disabled={busy !== null} onClick={() => void cancel()}>
            {busy === "cancel" ? "Cancelling…" : "Cancel"}
          </button>
        )}
      </div>
      {connected && (
        <p role="status" className="text-xs text-success">
          Context7 connected. The API key below is now current.
        </p>
      )}
      {pending && (
        <div className="space-y-1 text-xs text-muted">
          <p>
            Enter code <code className="font-mono text-ink">{pending.user_code}</code> at{" "}
            <a
              className="text-primary hover:underline"
              href={pending.verification_uri_complete ?? pending.verification_uri}
              target="_blank"
              rel="noreferrer"
            >
              Context7
            </a>
            .
          </p>
          <p>Waiting for approval…</p>
        </div>
      )}
      {error && (
        <p role="alert" className="text-xs text-error break-words">
          {error}
        </p>
      )}
    </div>
  );
}
