"use client";

import Link from "next/link";
import { RefreshCw } from "lucide-react";
import type { SandboxCost, SandboxSummary } from "@dashboard/types";
import { formatDurationCompact, formatUsdCost } from "@/lib/format";

const workspaces = (count: number) => `${count} workspace${count === 1 ? "" : "s"}`;

function optionLabel(sandbox: SandboxSummary) {
  const runtime = sandbox.features?.vm ? "VM" : "Standard";
  const state = sandbox.booting ? " · booting" : "";
  return `${sandbox.name || sandbox.id} · ${runtime} · ${workspaces(sandbox.workspace_count ?? 0)}${state}`;
}

function remainingSeconds(sandbox: SandboxSummary): number | null {
  if (!sandbox.created_at || !sandbox.timeout_secs) return null;
  const left = sandbox.timeout_secs - (Date.now() - new Date(sandbox.created_at).getTime()) / 1000;
  return Number.isFinite(left) ? Math.max(0, left) : null;
}

/**
 * Where the next Builder Workspace runs: a running sandbox whose features cover the selection,
 * or a new one (ADR 0121). Selecting an existing sandbox shows what it is, read-only.
 */
export function SandboxPicker({
  eligible,
  selectedId,
  sandboxCosts,
  refreshing,
  onChoose,
  onRefresh,
}: {
  eligible: SandboxSummary[];
  selectedId: string | null;
  sandboxCosts: Record<string, SandboxCost>;
  refreshing: boolean;
  onChoose: (sandboxId: string | null) => void;
  onRefresh: () => void;
}) {
  const selected = eligible.find((sandbox) => sandbox.id === selectedId) ?? null;
  const cost = selected ? sandboxCosts[selected.id]?.cost_usd : undefined;
  const left = selected ? remainingSeconds(selected) : null;

  return (
    <div
      id="builder-sandbox-picker"
      className="flex flex-col gap-1.5 px-3 py-2.5 rounded-xl bg-canvas border border-hairline text-xs max-w-full"
    >
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor="builder-sandbox-select" className="font-semibold text-body-strong">
          Sandbox
        </label>
        <select
          id="builder-sandbox-select"
          value={selectedId ?? ""}
          onChange={(e) => onChoose(e.target.value || null)}
          className="flex-1 min-w-[12rem] max-w-full bg-surface-soft border border-hairline rounded-lg px-2.5 py-2 sm:py-1.5 text-base sm:text-xs text-ink focus:outline-none focus:border-primary"
        >
          <option value="">Launch new sandbox</option>
          {eligible.map((sandbox) => (
            <option key={sandbox.id} value={sandbox.id}>
              {optionLabel(sandbox)}
            </option>
          ))}
        </select>
        <Link
          href="/sandboxes"
          className="text-primary hover:text-primary-active underline-offset-2 hover:underline font-medium"
        >
          Sandboxes
        </Link>
        <button
          type="button"
          disabled={refreshing}
          onClick={onRefresh}
          aria-label="Refresh sandboxes"
          title="Refresh sandboxes"
          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md bg-surface-soft hover:bg-surface-card border border-hairline text-muted hover:text-ink transition-colors disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin text-primary" : ""}`} />
          <span className="sr-only sm:not-sr-only">Refresh</span>
        </button>
      </div>

      {selected ? (
        <p className="text-muted break-words">
          {selected.booting ? "Booting — your prompt waits for it. " : ""}
          {selected.features?.vm ? "VM sandbox" : "Standard sandbox"} ·{" "}
          {selected.workspace_count === 1
            ? "1 workspace uses this sandbox"
            : `${workspaces(selected.workspace_count ?? 0)} share this sandbox`}
          {typeof cost === "number" ? ` · ${formatUsdCost(cost)} so far` : ""}
          {left !== null ? ` · ${formatDurationCompact(left)} left` : ""}. Terminating it stops every
          workspace on it.
        </p>
      ) : (
        <p className="text-muted">
          {eligible.length === 0
            ? "No running sandbox has the selected features. "
            : "A new sandbox boots with the selected features. "}
          Launching one takes about a minute.
        </p>
      )}
    </div>
  );
}
