"use client";

import { useState } from "react";
import { LoaderCircle, Send } from "lucide-react";
import {
  currentRound,
  isAwaitingAnswers,
  roundAnswersComplete,
  type AnswerDraft,
  type AnswerInput,
  type VerificationFindings,
  type VerificationRound,
  type VerificationSession,
} from "@/lib/dashboard/issue-workspace";

const button =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-hairline bg-canvas px-3 py-2 text-sm font-medium hover:bg-surface-soft disabled:cursor-not-allowed disabled:opacity-45";
const input =
  "w-full rounded-lg border border-hairline bg-canvas px-2.5 py-2 text-sm";

function Evidence({ evidence }: { evidence: VerificationFindings["evidence"] }) {
  return (
    <ul aria-label="Round evidence" className="mt-2 space-y-2 text-sm">
      {evidence.map((item, index) => (
        <li
          key={`${item.file}-${index}`}
          className="rounded-xl border border-hairline bg-surface-soft p-2"
        >
          <p className="font-mono text-xs text-primary-active">
            {item.file}
            {item.lines ? `:${item.lines}` : ""}
          </p>
          {item.note && <p className="mt-1 text-xs text-muted">{item.note}</p>}
        </li>
      ))}
    </ul>
  );
}

export function VerificationRoundHistory({
  rounds,
}: {
  rounds: VerificationRound[];
}) {
  const visible = rounds.filter((round) => round.state !== "awaiting");
  if (!visible.length) return null;
  return (
    <section aria-label="Verification round history" className="space-y-3">
      <h3 className="text-sm font-semibold">Round history</h3>
      {visible.map((round) => (
        <article
          key={round.index}
          aria-label={`Verification round ${round.index}`}
          className="space-y-2 rounded-xl border border-hairline bg-canvas p-3"
        >
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="text-sm font-semibold">Round {round.index}</h4>
            <span className="rounded-full border border-hairline bg-surface-soft px-2 py-0.5 text-[11px] text-muted">
              {round.state}
            </span>
          </div>
          <ul aria-label={`Round ${round.index} questions`} className="space-y-2 text-sm">
            {round.questions.map((question) => (
              <li key={question.id} className="rounded-lg bg-surface-soft p-2">
                <p>{question.text}</p>
                <p className="mt-1 text-xs text-muted">
                  Recommended answer: {question.recommended_answer}
                </p>
                {question.answer && (
                  <p className="mt-1 text-xs">
                    <span className="font-semibold">
                      {question.answer.mode === "yes" ? "Yes" : "Custom Answer"}:
                    </span>{" "}
                    {question.answer.text}
                  </p>
                )}
              </li>
            ))}
          </ul>
          {round.findings && (
            <div className="text-sm">
              <p className="text-muted">{round.findings.summary}</p>
              <Evidence evidence={round.findings.evidence} />
            </div>
          )}
        </article>
      ))}
    </section>
  );
}

export function VerificationRoundAnswers({
  session,
  submitting,
  onSubmit,
}: {
  session: VerificationSession;
  submitting: boolean;
  onSubmit: (round: number, answers: AnswerInput[]) => void;
}) {
  const round = currentRound(session);
  const [drafts, setDrafts] = useState<Record<string, AnswerDraft>>({});
  if (!isAwaitingAnswers(session) || !round) return null;
  const complete = roundAnswersComplete(round, drafts);
  const setMode = (questionId: string, mode: AnswerDraft["mode"]) =>
    setDrafts((current) => ({
      ...current,
      [questionId]: { mode, custom: current[questionId]?.custom ?? "" },
    }));
  const setCustom = (questionId: string, custom: string) =>
    setDrafts((current) => ({
      ...current,
      [questionId]: { mode: "custom", custom },
    }));
  const submit = () => {
    if (!complete || submitting) return;
    onSubmit(
      round.index,
      round.questions
        .filter((question) => question.state === "pending")
        .map((question) => {
          const draft = drafts[question.id];
          return draft?.mode === "custom"
            ? {
                question_id: question.id,
                mode: "custom" as const,
                custom_answer: draft.custom.trim(),
              }
            : { question_id: question.id, mode: "yes" as const };
        }),
    );
  };
  return (
    <section
      aria-label={`Verification round ${round.index} answers`}
      className="space-y-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Round {round.index} questions</h3>
        <span className="rounded-full border border-warning/30 bg-warning/10 px-2 py-0.5 text-[11px] font-semibold text-warning">
          Answers required
        </span>
      </div>
      {round.questions.map((question) => (
        <fieldset
          key={question.id}
          className="space-y-2 rounded-xl border border-hairline bg-canvas p-3"
        >
          <legend className="px-1 text-sm font-medium">{question.text}</legend>
          <p className="text-xs text-muted">
            Recommended answer: {question.recommended_answer}
          </p>
          <div className="flex flex-wrap gap-4 text-sm">
            <label className="inline-flex items-center gap-2">
              <input
                type="radio"
                name={`answer-${question.id}`}
                checked={drafts[question.id]?.mode === "yes"}
                onChange={() => setMode(question.id, "yes")}
              />
              Yes
            </label>
            <label className="inline-flex items-center gap-2">
              <input
                type="radio"
                name={`answer-${question.id}`}
                checked={drafts[question.id]?.mode === "custom"}
                onChange={() => setMode(question.id, "custom")}
              />
              Custom Answer
            </label>
          </div>
          {drafts[question.id]?.mode === "custom" && (
            <textarea
              aria-label={`Custom answer for ${question.id}`}
              className={`${input} min-h-20`}
              value={drafts[question.id]?.custom ?? ""}
              onChange={(event) => setCustom(question.id, event.target.value)}
              placeholder="Supply a different answer, including disagreement."
            />
          )}
        </fieldset>
      ))}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          className={button}
          disabled={!complete || submitting}
          onClick={submit}
        >
          {submitting ? (
            <LoaderCircle className="h-4 w-4 animate-spin" />
          ) : (
            <Send className="h-4 w-4" />
          )}
          {submitting ? "Submitting…" : "Submit answers"}
        </button>
        {!complete && (
          <span className="text-xs text-muted">
            Answer every question before submitting.
          </span>
        )}
        {submitting && (
          <span role="status" className="text-xs text-muted">
            Continuing the same verification session…
          </span>
        )}
      </div>
    </section>
  );
}

export function OperatorQuestionForm({
  asking,
  onAsk,
}: {
  asking: boolean;
  onAsk: (text: string) => Promise<boolean>;
}) {
  const [text, setText] = useState("");
  const submit = async () => {
    if (!text.trim() || asking) return;
    if (await onAsk(text)) setText("");
  };
  return (
    <section aria-label="Operator question" className="space-y-2">
      <label htmlFor="operator-question" className="text-sm font-semibold">
        Ask the agent a question or challenge a finding
      </label>
      <textarea
        id="operator-question"
        className={`${input} min-h-20`}
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder="Ask about the evidence or challenge the recommendation."
      />
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          className={button}
          disabled={!text.trim() || asking}
          onClick={() => void submit()}
        >
          {asking ? (
            <LoaderCircle className="h-4 w-4 animate-spin" />
          ) : (
            <Send className="h-4 w-4" />
          )}
          {asking ? "Asking…" : "Ask question"}
        </button>
        {asking && (
          <span role="status" className="text-xs text-muted">
            Continuing the same verification session…
          </span>
        )}
      </div>
    </section>
  );
}
