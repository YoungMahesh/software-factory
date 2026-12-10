"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import type { Decision } from "@dashboard/types";
import { AlertTriangle, CheckCircle2, Clock3, ExternalLink, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";

const KIND_LABELS: Record<string, string> = {
  "project-feature-adoption": "Feature adoption",
  "absorption-proposal": "Project Absorption proposal",
  "host-key-pin": "Factory Host SSH key",
  "credential-refresh": "Credential refresh",
  "verification-risk": "Verification risk",
  "deploy-approval": "Deploy approval",
};

function stateStyles(state: Decision["state"]) {
  if (state === "approved") {
    return {
      badge: "border-success/40 bg-success/15 text-success",
      Icon: CheckCircle2,
      label: "approved",
    };
  }
  if (state === "declined") {
    return {
      badge: "border-error/40 bg-error/15 text-error",
      Icon: XCircle,
      label: "declined",
    };
  }
  return {
    badge: "border-warning/40 bg-warning/15 text-warning",
    Icon: Clock3,
    label: "pending",
  };
}

function safeHref(raw: string | null | undefined): string | null {
  if (!raw) return null;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export function DecisionCard({
  decision,
  busy = false,
  showProjectLink = false,
  onAnswer,
  onApproveAndProvision,
  footer,
}: {
  decision: Decision;
  busy?: boolean;
  showProjectLink?: boolean;
  onAnswer?: (
    decisionId: string,
    payload: { decision: "approved" | "declined"; expected_sha256: string; note?: string },
  ) => void | Promise<unknown>;
  onApproveAndProvision?: (decision: Decision, note?: string) => void | Promise<unknown>;
  footer?: ReactNode;
}) {
  const [note, setNote] = useState("");
  const style = stateStyles(decision.state);
  const StateIcon = style.Icon;
  const kindLabel = KIND_LABELS[decision.kind] ?? decision.kind;
  const leakBlocked = decision.kind === "absorption-proposal" && (!decision.leak_check || !decision.leak_check.passed);
  const canApprove = decision.state === "pending" && decision.sha256_valid && !leakBlocked && !busy;
  const canDecline = decision.state === "pending" && decision.sha256_valid && !busy;

  const answerFeatures = Array.isArray(decision.answer?.features)
    ? (decision.answer?.features as unknown[]).map(String)
    : Array.isArray(decision.details?.features)
      ? (decision.details?.features as unknown[]).map(String)
      : [];
  const answerEmails = Array.isArray(decision.answer?.signup_emails)
    ? (decision.answer?.signup_emails as unknown[]).map(String)
    : Array.isArray(decision.details?.signup_emails)
      ? (decision.details?.signup_emails as unknown[]).map(String)
      : [];
  const answerNote = typeof decision.answer?.note === "string" ? decision.answer.note : null;

  return (
    <article
      data-decision-id={decision.id}
      className="rounded-2xl border border-hairline bg-surface-soft p-4 sm:p-5 space-y-3 shadow-xs min-w-0"
    >
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2.5 min-w-0">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border border-hairline bg-canvas text-body">
              {kindLabel}
            </span>
            <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${style.badge}`}>
              <StateIcon className="w-3 h-3" />
              {style.label}
            </span>
            {decision.repo && (
              showProjectLink ? (
                <Link
                  href={`/projects?repo=${encodeURIComponent(decision.repo)}`}
                  className="px-2 py-0.5 rounded-full text-[11px] font-mono bg-primary/10 border border-primary/30 text-primary-active hover:underline"
                >
                  {decision.repo}
                </Link>
              ) : (
                <span className="px-2 py-0.5 rounded-full text-[11px] font-mono bg-surface-card border border-hairline text-muted">
                  {decision.repo}
                </span>
              )
            )}
          </div>
          <h3 className="text-sm sm:text-base font-semibold text-ink break-words">{decision.title}</h3>
          <p className="text-[11px] text-muted font-mono break-words">
            {decision.id} · who may answer: {decision.who_may_answer} · created {decision.created_at}
          </p>
        </div>

        <div
          className="text-[11px] font-mono px-2 py-1 rounded-lg bg-canvas border border-hairline text-muted flex-shrink-0 self-start"
          title={`SHA-256: ${decision.sha256}`}
        >
          sha256: {decision.sha256.slice(0, 12)}…
        </div>
      </div>

      {!decision.sha256_valid && (
        <div role="alert" className="rounded-xl border border-error/40 bg-error/10 p-3 text-xs text-error flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <span>
            Exact text integrity check failed: the stored text no longer matches its recorded SHA-256 digest. Answering is disabled.
          </span>
        </div>
      )}

      <div className="space-y-1">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">Exact confirmation text</div>
        <pre className="rounded-xl border border-hairline bg-canvas p-3 text-xs font-mono text-ink whitespace-pre-wrap break-words overflow-x-auto">
          {decision.exact_text}
        </pre>
      </div>

      {decision.leak_check && (
        <div
          className={`rounded-xl border p-3 text-xs space-y-1.5 ${
            decision.leak_check.passed
              ? "border-success/40 bg-success/10 text-ink"
              : "border-error/40 bg-error/10 text-error"
          }`}
        >
          <div className="font-semibold flex items-center gap-1.5">
            {decision.leak_check.passed ? (
              <ShieldCheck className="w-4 h-4 text-success flex-shrink-0" />
            ) : (
              <ShieldAlert className="w-4 h-4 text-error flex-shrink-0" />
            )}
            <span>
              Leak check: {decision.leak_check.passed ? "Passed" : "Refused"}
            </span>
          </div>
          {decision.leak_check.refusals.length > 0 && (
            <ul className="list-disc pl-5 space-y-0.5">
              {decision.leak_check.refusals.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          )}
          {decision.leak_check.warnings.length > 0 && (
            <ul className="list-disc pl-5 space-y-0.5 text-warning">
              {decision.leak_check.warnings.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          )}
          {decision.leak_check.notes.length > 0 && (
            <ul className="list-disc pl-5 space-y-0.5 text-muted">
              {decision.leak_check.notes.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {decision.evidence.length > 0 && (
        <div className="space-y-1">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">Evidence</div>
          <ul className="space-y-1">
            {decision.evidence.map((item, idx) => {
              const link = safeHref(item.url);
              return (
                <li key={idx} className="text-xs rounded-lg border border-hairline bg-canvas px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <span className="font-medium text-ink">{item.label}</span>
                    {item.detail && <span className="text-muted"> — {item.detail}</span>}
                  </div>
                  {link && (
                    <a
                      href={link}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-primary-active hover:underline flex-shrink-0"
                    >
                      <span>Open</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {decision.state !== "pending" && (
        <div className="rounded-xl border border-hairline bg-canvas px-3 py-2 text-xs text-muted space-y-1">
          <div>
            Answered <span className="font-semibold text-ink">{decision.state}</span>
            {decision.answered_by ? ` by ${decision.answered_by}` : ""}
            {decision.answered_at ? ` at ${decision.answered_at}` : ""}
          </div>
          {answerFeatures.length > 0 && (
            <div>
              Confirmed features: <span className="font-mono text-ink">{answerFeatures.join(", ")}</span>
            </div>
          )}
          {answerEmails.length > 0 && (
            <div>
              Sign-up allowlist: <span className="font-mono text-ink">{answerEmails.join(", ")}</span>
            </div>
          )}
          {answerNote && <div>Note: {answerNote}</div>}
        </div>
      )}

      {decision.state === "pending" && onAnswer && (
        <div className="pt-1 space-y-2.5 border-t border-hairline">
          <input
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Optional decision note..."
            aria-label={`Decision note for ${decision.id}`}
            className="w-full rounded-lg border border-hairline bg-canvas px-3 py-2 text-base sm:text-xs text-ink placeholder:text-muted-soft focus:outline-none focus:border-primary"
          />
          <div className="flex flex-wrap gap-2">
            {onApproveAndProvision && decision.kind === "project-feature-adoption" ? (
              <button
                type="button"
                disabled={!canApprove}
                onClick={() => void onApproveAndProvision(decision, note.trim() || undefined)}
                className="inline-flex items-center justify-center px-3.5 py-2 rounded-lg bg-primary hover:bg-primary-active text-on-primary text-xs font-semibold disabled:opacity-45 disabled:cursor-not-allowed"
              >
                Approve &amp; Provision
              </button>
            ) : null}
            <button
              type="button"
              disabled={!canApprove}
              onClick={() =>
                void onAnswer(decision.id, {
                  decision: "approved",
                  expected_sha256: decision.sha256,
                  ...(note.trim() ? { note: note.trim() } : {}),
                })
              }
              className={`inline-flex items-center justify-center px-3.5 py-2 rounded-lg text-xs font-semibold disabled:opacity-45 disabled:cursor-not-allowed ${
                onApproveAndProvision && decision.kind === "project-feature-adoption"
                  ? "border border-hairline bg-canvas hover:bg-surface-card text-ink"
                  : "bg-primary hover:bg-primary-active text-on-primary"
              }`}
            >
              Approve
            </button>
            <button
              type="button"
              disabled={!canDecline}
              onClick={() =>
                void onAnswer(decision.id, {
                  decision: "declined",
                  expected_sha256: decision.sha256,
                  ...(note.trim() ? { note: note.trim() } : {}),
                })
              }
              className="inline-flex items-center justify-center px-3.5 py-2 rounded-lg border border-error/40 bg-error/10 hover:bg-error/20 text-error text-xs font-semibold disabled:opacity-45 disabled:cursor-not-allowed"
            >
              Decline
            </button>
          </div>
        </div>
      )}

      {footer}
    </article>
  );
}
