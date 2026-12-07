import type { Observable } from "./store";
import type { AutomationSelection } from "./automations";

/** One GitHub Issue relationship shown as context on the issue page. */
export interface IssueDependency {
  repo: string;
  number: number;
  title: string;
  url: string;
  state: string;
}

/** A direct Issue read, independent of Inbox eligibility or the retained graph. */
export interface IssueDetail {
  repo: string;
  number: number;
  title: string;
  body: string;
  state: string;
  labels: string[];
  url: string;
  updated_at: string;
  fingerprint: string;
  blocked_by: IssueDependency[];
  blocking: IssueDependency[];
  dependencies_known: boolean;
  dependency_error: string | null;
  fetched_at: string;
}

export type VerificationState =
  | "queued"
  | "preparing"
  | "verifying"
  | "awaiting_answers"
  | "ready"
  | "needs_decision"
  | "quota_blocked"
  | "failed"
  | "cancelled";

export interface VerificationIssueVersion {
  title: string;
  body: string;
  labels: string[];
  fingerprint: string;
  updated_at: string;
}

export interface VerificationBaseline {
  ref: string;
  commit: string;
  verified_at: string;
}

export interface VerificationEvidence {
  file: string;
  lines?: string | null;
  code?: string | null;
  note?: string | null;
}

export interface VerificationAnswer {
  mode: "yes" | "custom";
  text: string;
}

export interface VerificationQuestion {
  id: string;
  round: number;
  text: string;
  recommended_answer: string;
  state: "pending" | "answered";
  answer?: VerificationAnswer | null;
}

export interface VerificationFindings {
  recommendation: "valid" | "close" | "update";
  summary: string;
  evidence: VerificationEvidence[];
  proposed_title?: string | null;
  proposed_body?: string | null;
  close_comment?: string | null;
  questions: VerificationQuestion[];
}

export interface VerificationRound {
  index: number;
  state: "pending" | "awaiting" | "submitted";
  questions: VerificationQuestion[];
  findings: VerificationFindings | null;
  created_at: string;
  submitted_at: string | null;
}

export interface OperatorQuestion {
  id: string;
  text: string;
  state: "queued" | "answered";
  reply?: string | null;
  asked_at: string;
  answered_at?: string | null;
}

export type ActionName = "close" | "update";

export type ActionReceiptState =
  | "intent"
  | "comment_posted"
  | "closed"
  | "update_applied"
  | "failed"
  | "needs_verification";

/** The exact reviewed payloads the backend will apply on explicit confirmation. */
export interface ReviewedActions {
  close_comment: string | null;
  update_title: string | null;
  update_body: string | null;
  stale: boolean;
  stale_reason: string | null;
}

/** Durable idempotency receipt for one reviewed action and version. */
export interface ActionReceipt {
  id: string;
  session_id: string;
  action: ActionName;
  reviewed_version: string;
  state: ActionReceiptState;
  payload: Record<string, string>;
  marker: string | null;
  detail: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReviewedActionOutcome {
  action: ActionName;
  receipt: ActionReceipt;
  applied: boolean;
  partial: boolean;
  message: string;
}

export interface ReviewedActionInput {
  action: ActionName;
  expectedVersion: string;
  comment?: string;
  title?: string;
  body?: string;
}

export interface UpdatePreview {
  field: "title" | "body";
  before: string;
  after: string;
  changed: boolean;
}

export interface VerificationSession {
  id: string;
  repo: string;
  number: number;
  state: VerificationState;
  issue_version: VerificationIssueVersion;
  baseline: VerificationBaseline | null;
  model: AutomationSelection;
  findings: VerificationFindings | null;
  /** The current round's questions, kept in sync by the backend. */
  questions: VerificationQuestion[];
  rounds: VerificationRound[];
  operator_questions: OperatorQuestion[];
  stale?: boolean;
  stale_reason?: string | null;
  reviewed_actions?: ReviewedActions | null;
  action_receipts?: ActionReceipt[];
  image_digest?: string | null;
  error: string | null;
  failure_stage: "preparation" | "execution" | null;
  thread_id?: string | null;
  container_id?: string | null;
  workspace_path?: string | null;
  project_id?: string | null;
  continue_pending?: boolean;
  pending_round?: number | null;
  pending_question_id?: string | null;
  remaining_seconds?: number | null;
  created_at: string;
  updated_at: string;
  claimed_at: string | null;
  verified_at: string | null;
  finished_at: string | null;
  deadline_at: string | null;
}

export interface AnswerDraft {
  mode: "yes" | "custom";
  custom: string;
}

export interface AnswerInput {
  question_id: string;
  mode: "yes" | "custom";
  custom_answer?: string;
}

export interface IssueWorkspaceState {
  repo: string;
  number: number | null;
  issue: IssueDetail | null;
  loading: boolean;
  error: string;
  session: VerificationSession | null;
  sessionLoading: boolean;
  sessionStarting: boolean;
  sessionAnswering: boolean;
  sessionAsking: boolean;
  sessionError: string;
  actionBusy: ActionName | null;
  actionError: string;
  lastAction: ReviewedActionOutcome | null;
}

export interface IssueWorkspaceDeps {
  request?: typeof fetch;
  interval?: (fn: () => void, ms: number) => ReturnType<typeof setInterval>;
  clearInterval?: (handle: ReturnType<typeof setInterval>) => void;
}

export interface IssueWorkspace extends Observable<IssueWorkspaceState> {
  /** Read the Issue for the current route; a successful read for the same route is reused. */
  load(repo: string, number: number): Promise<void>;
  /** Re-read only the Issue, keeping the previous read visible while the request is in flight. */
  refresh(): Promise<void>;
  /** Load the latest verification session for the route, or null. */
  loadSession(repo: string, number: number): Promise<void>;
  /** Start a session, or return the blocking one. A terminal session is history. */
  startVerification(
    repo: string,
    number: number,
    selection: AutomationSelection,
  ): Promise<void>;
  /** Answer every pending question in one round and continue the same session. */
  answerRound(
    sessionId: string,
    round: number,
    answers: AnswerInput[],
  ): Promise<void>;
  /** Ask an operator question or challenge against ready findings. */
  askQuestion(sessionId: string, text: string): Promise<boolean>;
  /** Apply exactly one explicitly confirmed reviewed Close or Update action. */
  applyAction(
    sessionId: string,
    input: ReviewedActionInput,
  ): Promise<ReviewedActionOutcome | null>;
  /** Fetch one progress update while a verification is queued, preparing, or verifying. */
  pollSession(): Promise<void>;
  stopPolling(): void;
}
