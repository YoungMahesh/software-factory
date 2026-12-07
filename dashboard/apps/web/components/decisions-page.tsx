"use client";

import { useContext, useMemo, useState } from "react";
import Link from "next/link";
import type { Decision } from "@dashboard/types";
import { CheckSquare, RefreshCw } from "lucide-react";
import { DecisionCard } from "@/components/decision-card";
import { useSearchQuery } from "@/components/search-query";
import { DashboardContext } from "@/hooks/use-dashboard";
import { useModule } from "@/hooks/use-module";
import type { Decisions } from "@/lib/dashboard/decisions";

type FilterTab = "pending" | "answered" | "all";

function DecisionsFromContext() {
  const dashboard = useContext(DashboardContext);
  if (!dashboard) return null;
  return <DecisionsWithModule decisionsModule={dashboard.decisions} />;
}

function DecisionsWithModule({ decisionsModule }: { decisionsModule: Decisions }) {
  const state = useModule(decisionsModule);
  return (
    <DecisionsView
      decisions={state.decisions}
      loading={state.loading}
      loaded={state.loaded}
      error={state.error}
      answeringId={state.answeringId}
      onRefresh={() => void decisionsModule.load(false)}
      onAnswer={(id, payload) => decisionsModule.answer(id, payload)}
    />
  );
}

export function DecisionsView({
  decisions,
  loading = false,
  loaded = true,
  error = null,
  answeringId = null,
  onRefresh,
  onAnswer,
}: {
  decisions: Decision[];
  loading?: boolean;
  loaded?: boolean;
  error?: string | null;
  answeringId?: string | null;
  onRefresh?: () => void;
  onAnswer?: (
    id: string,
    payload: { decision: "approved" | "declined"; expected_sha256: string; note?: string },
  ) => void | Promise<unknown>;
}) {
  const { searchQuery } = useSearchQuery();
  const [tab, setTab] = useState<FilterTab>("pending");

  const pendingCount = useMemo(() => decisions.filter((d) => d.state === "pending").length, [decisions]);
  const answeredCount = useMemo(() => decisions.filter((d) => d.state !== "pending").length, [decisions]);

  const filtered = useMemo(() => {
    const q = searchQuery.toLowerCase().trim();
    return decisions.filter((item) => {
      if (tab === "pending" && item.state !== "pending") return false;
      if (tab === "answered" && item.state === "pending") return false;
      if (!q) return true;
      return (
        item.title.toLowerCase().includes(q) ||
        item.subject.toLowerCase().includes(q) ||
        (item.repo?.toLowerCase().includes(q) ?? false) ||
        item.kind.toLowerCase().includes(q) ||
        item.exact_text.toLowerCase().includes(q)
      );
    });
  }, [decisions, searchQuery, tab]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h2 className="text-base sm:text-lg font-semibold text-ink flex items-center gap-2">
            <CheckSquare className="w-4 h-4 text-primary" />
            <span>Decisions</span>
          </h2>
          <p className="mt-1 text-xs text-muted">
            Pending and answered operator decisions from the Central Config Store. Exact text and SHA-256 digests are checked before recording an answer.
          </p>
        </div>

        {onRefresh && (
          <button
            type="button"
            disabled={loading}
            onClick={onRefresh}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg border border-hairline bg-surface-soft hover:bg-surface-card text-xs font-medium text-ink disabled:opacity-45 self-start sm:self-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        )}
      </div>

      <div className="flex flex-wrap gap-1.5 bg-surface-soft p-1 rounded-xl border border-hairline w-full sm:w-fit">
        {(
          [
            ["pending", `Pending (${pendingCount})`],
            ["answered", `Answered (${answeredCount})`],
            ["all", `All (${decisions.length})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              tab === key
                ? "bg-primary text-on-primary"
                : "text-muted hover:text-ink hover:bg-surface-card/70"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-error/40 bg-error/10 px-4 py-3 text-xs text-error">
          Decisions could not be loaded: {error}
        </div>
      )}

      {!loaded && loading ? (
        <div className="rounded-xl border border-hairline bg-surface-soft px-4 py-8 text-center text-xs text-muted">
          Loading decisions...
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-xl border border-hairline bg-surface-soft px-4 py-8 text-center text-xs text-muted space-y-2">
          <p>
            {tab === "pending"
              ? "No pending decisions right now."
              : tab === "answered"
                ? "No answered decisions recorded yet."
                : "No decisions match the current filter."}
          </p>
          <p>
            <Link href="/projects" className="text-primary-active hover:underline font-medium">
              Go to Projects
            </Link>{" "}
            to connect a repository, scan its features, or prepare a confirmation decision.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((item) => (
            <DecisionCard
              key={item.id}
              decision={item}
              busy={answeringId === item.id}
              showProjectLink
              onAnswer={onAnswer}
              footer={
                item.repo && item.kind === "project-feature-adoption" && item.state === "approved" ? (
                  <div className="pt-2 border-t border-hairline flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="text-muted">Approved for {item.repo}. Continue provisioning or Step 4 on the project page.</span>
                    <Link
                      href={`/projects?repo=${encodeURIComponent(item.repo)}`}
                      className="inline-flex items-center px-3 py-1.5 rounded-lg bg-primary text-on-primary font-semibold hover:bg-primary-active"
                    >
                      Open in Projects
                    </Link>
                  </div>
                ) : undefined
              }
            />
          ))}
        </div>
      )}
    </div>
  );
}

export interface DecisionsPageProps {
  decisions?: Decision[];
  loading?: boolean;
  loaded?: boolean;
  error?: string | null;
  answeringId?: string | null;
  onRefresh?: () => void;
  onAnswer?: (
    id: string,
    payload: { decision: "approved" | "declined"; expected_sha256: string; note?: string },
  ) => void | Promise<unknown>;
}

export function DecisionsPage({
  decisions,
  loading,
  loaded,
  error,
  answeringId,
  onRefresh,
  onAnswer,
}: DecisionsPageProps) {
  const dashboard = useContext(DashboardContext);
  if (decisions !== undefined || !dashboard) {
    return (
      <DecisionsView
        decisions={decisions ?? []}
        loading={loading}
        loaded={loaded}
        error={error}
        answeringId={answeringId}
        onRefresh={onRefresh}
        onAnswer={onAnswer}
      />
    );
  }
  return <DecisionsFromContext />;
}
