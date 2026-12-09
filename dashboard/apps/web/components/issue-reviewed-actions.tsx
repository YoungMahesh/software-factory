"use client";

import { useState } from "react";
import {
  CircleAlert,
  CheckCircle2,
  LoaderCircle,
  PencilLine,
  XCircle,
} from "lucide-react";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { useIssueWorkspace } from "@/hooks/use-dashboard";
import {
  canApplyReviewedActions,
  hasUpdateChange,
  isSessionStale,
  latestActionReceipt,
  receiptLabel,
  receiptTone,
  reviewedCloseComment,
  reviewedUpdate,
  staleReason,
  updatePreview,
} from "@/lib/dashboard/issue-workspace";
import type {
  ActionName,
  ReviewedActionOutcome,
} from "@/lib/dashboard/issue-workspace";

const card = "rounded-2xl border border-hairline bg-surface-card p-4 shadow-sm";
const button =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-hairline bg-canvas px-3 py-2 text-sm font-medium hover:bg-surface-soft disabled:cursor-not-allowed disabled:opacity-45";
const primaryButton =
  "inline-flex items-center justify-center gap-2 rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-on-primary hover:bg-primary-active disabled:cursor-not-allowed disabled:opacity-45";
const field =
  "w-full rounded-lg border border-hairline bg-canvas px-2.5 py-2 text-sm";

function timestamp(value: string | null | undefined) {
  if (!value || Number.isNaN(new Date(value).getTime())) return "Unknown";
  return `${new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value))} UTC`;
}

function toneClass(tone: "success" | "warning" | "error" | "muted") {
  if (tone === "success") return "border-success/30 bg-success/10 text-success";
  if (tone === "error") return "border-error/40 bg-error/5 text-error";
  if (tone === "warning") return "border-warning/30 bg-warning/10 text-warning";
  return "border-hairline bg-surface-soft text-muted";
}

function receiptMessage(
  receipt: NonNullable<ReturnType<typeof latestActionReceipt>>,
  lastAction: ReviewedActionOutcome | null,
) {
  if (lastAction?.receipt.id === receipt.id) return lastAction.message;
  return receipt.detail ?? "";
}

export default function IssueReviewedActions() {
  const workspace = useIssueWorkspace();
  const { session, issue, actionBusy, actionError, lastAction } = workspace;
  const [confirm, setConfirm] = useState<ActionName | null>(null);
  const [draft, setDraft] = useState<{ sessionId: string; text: string } | null>(
    null,
  );
  const [bodyDraft, setBodyDraft] = useState<{
    sessionId: string;
    text: string;
  } | null>(null);
  const reviewedComment = reviewedCloseComment(session);
  const comment =
    draft && draft.sessionId === session?.id ? draft.text : reviewedComment;
  const preview = updatePreview(session, issue);
  const update = reviewedUpdate(session);
  const body =
    bodyDraft && bodyDraft.sessionId === session?.id
      ? bodyDraft.text
      : (update.body ?? "");
  const bodyChanged =
    update.body !== null && body.trim() !== (issue?.body ?? "").trim();
  const missingBody = update.body !== null && !body.trim();
  const updateChanged = hasUpdateChange(session, issue) || bodyChanged;
  const ready = canApplyReviewedActions(session);
  const stale = isSessionStale(session);
  const receipts = [...(session?.action_receipts ?? [])];
  if (lastAction && !receipts.some((item) => item.id === lastAction.receipt.id)) {
    receipts.push(lastAction.receipt);
  }
  const latest = latestActionReceipt(session, lastAction);

  const apply = () => {
    if (!session || !confirm) return;
    const input =
      confirm === "close"
        ? {
            action: "close" as const,
            expectedVersion: session.issue_version.fingerprint,
            comment,
          }
        : {
            action: "update" as const,
            expectedVersion: session.issue_version.fingerprint,
            ...(update.title !== null ? { title: update.title } : {}),
            ...(update.body !== null ? { body } : {}),
          };
    setConfirm(null);
    void workspace.applyAction(session.id, input);
  };

  return (
    <section className={`${card} space-y-4`} aria-label="Reviewed actions">
      <div>
        <h2 className="flex items-center gap-2 font-semibold">
          <PencilLine className="h-4 w-4" />
          Reviewed actions
        </h2>
        <p className="mt-1 text-xs text-muted">
          Nothing is applied until you explicitly confirm. These actions change
          GitHub; they do not start implementation.
        </p>
      </div>

      {stale && session && (
        <div
          role="alert"
          className="space-y-1 rounded-xl border border-error/40 bg-error/5 p-3 text-sm text-error"
        >
          <p className="flex items-center gap-2 font-semibold">
            <CircleAlert className="h-4 w-4" />
            Refreshed verification is required
          </p>
          <p>{staleReason(session)}</p>
          <p className="text-xs text-muted">
            Run Review issue again and review new findings before closing or
            updating this Issue.
          </p>
        </div>
      )}

      {actionError && !stale && (
        <p role="alert" className="text-sm text-error">
          {actionError}
        </p>
      )}

      {!session || !session.findings ? (
        <p role="status" className="text-sm text-muted">
          Reviewed actions become available when verification findings are
          ready.
        </p>
      ) : !ready && !stale ? (
        <p role="status" className="text-sm text-muted">
          Reviewed actions require ready findings with no pending question
          round.
        </p>
      ) : ready ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <section
            aria-label="Close issue review"
            className="space-y-3 rounded-xl border border-hairline bg-canvas p-3"
          >
            <h3 className="font-semibold">Close issue</h3>
            <label className="block space-y-1 text-xs text-muted">
              Closing explanation
              <textarea
                aria-label="Closing explanation"
                className={`${field} min-h-28`}
                value={comment}
                onChange={(event) =>
                  session &&
                  setDraft({
                    sessionId: session.id,
                    text: event.target.value,
                  })
                }
              />
            </label>
            <p className="text-xs text-muted">
              This exact explanation is posted as the closing comment, then the
              Issue is closed. A retry reuses the same comment marker.
            </p>
            <button
              type="button"
              className={button}
              aria-label="Close issue"
              disabled={!comment.trim() || actionBusy !== null}
              onClick={() => setConfirm("close")}
            >
              {actionBusy === "close" ? (
                <LoaderCircle className="h-4 w-4 animate-spin" />
              ) : (
                <XCircle className="h-4 w-4" />
              )}
              {actionBusy === "close" ? "Closing…" : "Close issue"}
            </button>
          </section>

          <section
            aria-label="Update issue review"
            className="space-y-3 rounded-xl border border-hairline bg-canvas p-3"
          >
            <h3 className="font-semibold">Update issue</h3>
            {preview.length ? (
              <dl className="space-y-3 text-sm">
                {preview.map((item) => (
                  <div key={item.field}>
                    <dt className="text-xs font-semibold uppercase tracking-wide text-muted">
                      {item.field}
                    </dt>
                    <dd
                      aria-label={`${item.field} update preview`}
                      className="mt-1 space-y-1"
                    >
                      <details className="rounded-lg border border-error/20 bg-error/5 p-2 text-muted">
                        <summary className="cursor-pointer text-[11px] font-semibold uppercase tracking-wide text-error">
                          Before
                        </summary>
                        <div className="mt-1 whitespace-pre-wrap break-words">
                          {item.before || "(empty)"}
                        </div>
                      </details>
                      {item.field === "body" ? (
                        <label className="block space-y-1">
                          <span className="text-[11px] font-semibold uppercase tracking-wide text-success">
                            After (editable)
                          </span>
                          <textarea
                            aria-label="Reviewed update body"
                            className={`${field} min-h-64 font-mono text-xs`}
                            value={body}
                            onChange={(event) =>
                              session &&
                              setBodyDraft({
                                sessionId: session.id,
                                text: event.target.value,
                              })
                            }
                          />
                          <span className="block text-xs text-muted">
                            This exact text is applied. Edit it before confirming
                            if the reviewed wording needs a correction.
                          </span>
                        </label>
                      ) : (
                        <p className="whitespace-pre-wrap break-words rounded-lg border border-success/20 bg-success/5 p-2">
                          <span className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-success">
                            After
                          </span>
                          {item.after || "(empty)"}
                        </p>
                      )}
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="text-sm text-muted">
                No reviewed title or body update is available.
              </p>
            )}
            <p className="text-xs text-muted">
              Only these reviewed fields are applied. Labels and other GitHub
              fields are never changed here.
            </p>
            <button
              type="button"
              className={primaryButton}
              aria-label="Update issue"
              disabled={!updateChanged || missingBody || actionBusy !== null}
              onClick={() => setConfirm("update")}
            >
              {actionBusy === "update" ? (
                <LoaderCircle className="h-4 w-4 animate-spin" />
              ) : (
                <PencilLine className="h-4 w-4" />
              )}
              {actionBusy === "update" ? "Updating…" : "Update issue"}
            </button>
          </section>
        </div>
      ) : null}

      {receipts.length > 0 && (
        <section aria-label="Action receipts" className="space-y-2">
          <h3 className="text-sm font-semibold">Action receipts</h3>
          <ul className="space-y-2 text-sm">
            {receipts.map((receipt) => {
              const tone = receiptTone(receipt);
              return (
                <li
                  key={receipt.id}
                  role={tone === "error" ? "alert" : "status"}
                  className={`rounded-xl border p-3 ${toneClass(tone)}`}
                >
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {tone === "success" ? (
                      <CheckCircle2 className="h-4 w-4" />
                    ) : tone === "error" ? (
                      <CircleAlert className="h-4 w-4" />
                    ) : (
                      <LoaderCircle className="h-4 w-4" />
                    )}
                    {receipt.action === "close" ? "Close issue" : "Update issue"}{" "}
                    · {receiptLabel(receipt)}
                  </p>
                  {receiptMessage(receipt, lastAction) && (
                    <p className="mt-1 text-sm">
                      {receiptMessage(receipt, lastAction)}
                    </p>
                  )}
                  <p className="mt-1 text-xs opacity-80">
                    {timestamp(receipt.updated_at)}
                  </p>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      <ConfirmDialog
        options={
          confirm === "close" && session
            ? {
                title: `Close Issue #${session.number}?`,
                message:
                  "This posts the reviewed closing explanation and closes the Issue on GitHub. A changed Issue or main branch blocks the action.",
                confirmLabel: "Close issue",
                cancelLabel: "Keep open",
                destructive: true,
              }
            : confirm === "update" && session
              ? {
                  title: `Update Issue #${session.number}?`,
                  message:
                    "This applies exactly the reviewed title/body payload shown in the preview. A changed Issue or main branch blocks the action.",
                  confirmLabel: "Update issue",
                }
              : null
        }
        onConfirm={apply}
        onCancel={() => setConfirm(null)}
      />
      {latest && (
        <p className="sr-only" aria-live="polite">
          Latest action receipt: {receiptLabel(latest)}
        </p>
      )}
    </section>
  );
}
