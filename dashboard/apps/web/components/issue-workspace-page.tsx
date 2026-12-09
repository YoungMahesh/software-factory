"use client";

import { useEffect } from "react";
import Link from "next/link";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowLeft,
  ArrowUpRight,
  CircleAlert,
  LoaderCircle,
  RefreshCw,
} from "lucide-react";
import { useAutomationGraph, useAutomationInbox, useIssueWorkspace } from "@/hooks/use-dashboard";
import {
  automationGraphHref,
  issueWorkspaceHref,
} from "@/lib/dashboard/issue-links";
import type { IssueDependency } from "@/lib/dashboard/issue-workspace";
import IssueReviewedActions from "@/components/issue-reviewed-actions";
import IssueVerificationPanel from "@/components/issue-verification-panel";

const card = "rounded-2xl border border-hairline bg-surface-card p-4 shadow-sm";
const button =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-hairline bg-canvas px-3 py-2 text-sm font-medium hover:bg-surface-soft disabled:cursor-not-allowed disabled:opacity-45";
const bodyClass =
  "break-words text-sm leading-6 [&_h2]:mt-4 [&_h2]:font-semibold [&_h3]:mt-3 [&_h3]:font-semibold [&_p]:my-2 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5 [&_pre]:overflow-auto [&_pre]:bg-surface-soft [&_pre]:p-3 [&_a]:underline";

function timestamp(value: string | null | undefined) {
  if (!value || Number.isNaN(new Date(value).getTime())) return "Unknown";
  return `${new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value))} UTC`;
}

function githubIssueUrl(repo: string, number: number) {
  if (!repo.includes("/") || !Number.isInteger(number) || number < 1) {
    return null;
  }
  return `https://github.com/${repo}/issues/${number}`;
}

function stateClass(state: string) {
  return state.toLowerCase() === "open"
    ? "border-success/30 bg-success/10 text-success"
    : "border-hairline bg-surface-soft text-muted";
}

function DependencyList({
  title,
  items,
}: {
  title: string;
  items: IssueDependency[];
}) {
  return (
    <div>
      <h3 className="text-sm font-semibold">{title}</h3>
      <ul aria-label={title} className="mt-2 space-y-1.5 text-sm">
        {items.map((item) => (
          <li key={`${item.repo}#${item.number}`} className="flex flex-wrap items-baseline gap-2">
            <Link
              className="text-primary-active underline"
              href={issueWorkspaceHref(item.repo, item.number)}
            >
              {item.repo} #{item.number}: {item.title}
            </Link>
            <span className="rounded-full border border-hairline bg-canvas px-2 py-0.5 text-[11px] text-muted">
              {item.state}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function IssueWorkspacePage({
  repo,
  number,
}: {
  repo: string;
  number: number;
}) {
  const workspace = useIssueWorkspace();
  const graphModule = useAutomationGraph();
  const inbox = useAutomationInbox();
  const savedModel = inbox.settings?.models?.[0] ?? null;
  const selectRepository = inbox.selectRepository;
  const { issue, loading, error } = workspace;
  const load = workspace.load;
  const loadSession = workspace.loadSession;
  const stopPolling = workspace.stopPolling;
  const loadGraph = graphModule.load;
  const graph =
    graphModule.graph?.repo === repo ? graphModule.graph : null;
  const githubUrl = issue?.url ?? githubIssueUrl(repo, number);
  const backHref = automationGraphHref(repo);
  const hasDependencies = Boolean(
    issue && (issue.blocked_by.length || issue.blocking.length),
  );

  useEffect(() => {
    void load(repo, number);
  }, [repo, number, load]);

  useEffect(() => {
    if (repo) void loadGraph(repo);
  }, [repo, loadGraph]);

  useEffect(() => {
    if (repo) selectRepository(repo);
  }, [repo, selectRepository]);

  useEffect(() => {
    if (repo && number > 0) void loadSession(repo, number);
    return () => stopPolling();
  }, [repo, number, loadSession, stopPolling]);

  return (
    <div className="space-y-5">
      <nav aria-label="Issue workspace navigation" className="flex flex-wrap items-center gap-3 text-sm">
        <Link
          className="inline-flex items-center gap-2 text-primary-active underline"
          href={backHref}
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Issues
        </Link>
        <span className="text-muted">Automations / Issue #{number}</span>
      </nav>

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="min-w-0">
          <p className="text-sm text-muted">{repo || "No repository selected"} · Issue #{number}</p>
          <h1 className="mt-1 break-words text-2xl font-bold tracking-tight sm:text-3xl">
            {issue?.title ?? (error ? "Issue unavailable" : `Issue #${number}`)}
          </h1>
          {issue && (
            <p className="mt-2 text-xs text-muted">
              GitHub updated {timestamp(issue.updated_at)}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className={button}
            aria-label="Refresh issue"
            disabled={loading || !repo || number < 1}
            onClick={() => void workspace.refresh()}
          >
            {loading ? (
              <LoaderCircle className="h-4 w-4 animate-spin" />
            ) : (
              <RefreshCw className="h-4 w-4" />
            )}
            {loading ? "Loading…" : "Refresh issue"}
          </button>
          {githubUrl && (
            <a
              className={button}
              href={githubUrl}
              target="_blank"
              rel="noreferrer"
            >
              Open on GitHub
              <ArrowUpRight className="h-4 w-4" />
            </a>
          )}
        </div>
      </header>

      <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted">
        <span>Issue read: {issue ? timestamp(issue.fetched_at) : "Not loaded"}</span>
        <span>
          Issues snapshot:{" "}
          {graph
            ? timestamp(graph.refreshed_at)
            : graphModule.loading
              ? "Loading saved Issues snapshot…"
              : "No saved Issues snapshot"}
        </span>
      </div>

      {loading && (
        <div
          role="status"
          className={`${card} flex items-center gap-2 text-sm text-muted`}
        >
          <LoaderCircle className="h-4 w-4 animate-spin" />
          Loading Issue #{number} from GitHub…
        </div>
      )}

      {error && (
        <section
          role="alert"
          className="space-y-2 rounded-2xl border border-error/40 bg-error/5 p-4 text-sm text-error"
        >
          <p className="flex items-start gap-2">
            <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </p>
          <p className="text-muted">
            This page did not redirect to GitHub. You can retry the read or open
            the Issue explicitly.
          </p>
          {githubUrl && (
            <a
              className="inline-flex items-center gap-1 underline"
              href={githubUrl}
              target="_blank"
              rel="noreferrer"
            >
              Check this Issue on GitHub
              <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
          )}
        </section>
      )}

      {issue && (
        <>
          <section className={`${card} space-y-3`} aria-label="Issue summary">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${stateClass(issue.state)}`}
              >
                {issue.state}
              </span>
              {issue.labels.map((label) => (
                <span
                  key={label}
                  className="rounded-full border border-hairline bg-canvas px-2.5 py-1 text-xs text-muted"
                >
                  {label}
                </span>
              ))}
              {!issue.labels.length && (
                <span className="text-xs text-muted">No labels</span>
              )}
            </div>
            {issue.dependencies_known === false && issue.dependency_error && (
              <p role="status" className="text-xs text-warning">
                {issue.dependency_error}
              </p>
            )}
          </section>

          {hasDependencies && (
            <section
              className={`${card} grid gap-4 sm:grid-cols-2`}
              aria-label="Dependency context"
            >
              <DependencyList title="Blocked by" items={issue.blocked_by} />
              <DependencyList title="Blocking" items={issue.blocking} />
            </section>
          )}

          <IssueVerificationPanel repo={repo} number={number} preferred={savedModel} />

          <IssueReviewedActions />

          <section className={card} aria-label="Issue description">
            <h2 className="mb-3 font-semibold">Description</h2>
            <div className={bodyClass}>
              <Markdown
                remarkPlugins={[remarkGfm]}
                skipHtml
                components={{
                  img: ({ alt }) => <span>[Image: {alt || "attachment"}]</span>,
                  a: ({ href, children }) => (
                    <a href={href} target="_blank" rel="noreferrer">
                      {children}
                    </a>
                  ),
                }}
              >
                {issue.body || "This Issue has no description."}
              </Markdown>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
