"use client";

import { ISSUE_IMPROVEMENT_PROMPT_MAX_LENGTH } from "@dashboard/types";

const field =
  "w-full bg-canvas border border-hairline focus:border-primary rounded-lg px-3 py-2.5 sm:py-2 text-base sm:text-sm text-ink focus:outline-none";

/**
 * The shared Issue Improvement Prompt (ADR 0128). Saved with the rest of Factory Settings and read
 * each time Improve runs on an Issue Draft; the reply format and the untrusted-input rule are fixed
 * in the Factory Backend and not offered here.
 */
export function IssueImprovementSection({
  value,
  defaultText,
  onChange,
}: {
  value: string;
  defaultText: string;
  onChange: (value: string) => void;
}) {
  const empty = !value.trim();
  return (
    <section
      id="settings-issue-improvement"
      className="bg-surface-soft border border-hairline rounded-2xl p-4 sm:p-6 shadow-sm space-y-4"
    >
      <div>
        <h4 className="text-base font-semibold text-ink">Issue Improvement Prompt</h4>
        <p className="text-xs sm:text-sm text-muted">
          The instructions the Writing Model follows when you click Improve on a Scratchpad Issue Draft: what to
          ask, what to leave out, how to word the issue. Shared by every operator and used for every repository
          and issue type. The draft and the repository&apos;s issue templates are added after it, and the JSON
          reply format is fixed, so an edit cannot break parsing.
        </p>
      </div>
      <textarea
        id="settings-issue-improvement-prompt"
        aria-label="Issue Improvement Prompt"
        rows={16}
        maxLength={ISSUE_IMPROVEMENT_PROMPT_MAX_LENGTH}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className={`${field} font-mono text-xs sm:text-xs resize-y`}
      />
      <p className="text-xs text-muted">{`${value.length.toLocaleString("en-US")} / ${ISSUE_IMPROVEMENT_PROMPT_MAX_LENGTH.toLocaleString("en-US")}`}</p>
      {empty && (
        <p role="status" className="text-xs text-error">
          The prompt cannot be empty. Reset it to the default or write your own.
        </p>
      )}
      <button
        id="settings-issue-improvement-reset"
        type="button"
        disabled={!defaultText || value === defaultText}
        onClick={() => onChange(defaultText)}
        className="inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-sm font-semibold transition-colors disabled:opacity-50 bg-surface-card border border-hairline text-ink hover:bg-canvas"
      >
        Reset to default
      </button>
    </section>
  );
}
