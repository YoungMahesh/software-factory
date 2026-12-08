import { z } from "zod";
import raw from "./automation-run-lifecycle.json";

/**
 * One Automation Run status as the Factory Backend declares it. The fixture is
 * generated from `sandboxes/sandbox/automations/_models.py` and pinned by a
 * Python test, so the dashboard never keeps a second status table (ADR 0148).
 */
export const RunLifecycleEntrySchema = z.object({
  status: z.string(),
  active: z.boolean(),
  terminal: z.boolean(),
  worker_slot: z.boolean(),
  resumable: z.boolean(),
  session_state: z.string(),
});

export type RunLifecycleEntry = z.infer<typeof RunLifecycleEntrySchema>;

export const RUN_LIFECYCLE = z.array(RunLifecycleEntrySchema).parse(raw);

export const ACTIVE_RUN_STATUSES = RUN_LIFECYCLE.filter((row) => row.active).map((row) => row.status);
export const TERMINAL_RUN_STATUSES = RUN_LIFECYCLE.filter((row) => row.terminal).map((row) => row.status);
export const WORKER_SLOT_RUN_STATUSES = RUN_LIFECYCLE.filter((row) => row.worker_slot).map((row) => row.status);
export const RESUMABLE_RUN_STATUSES = RUN_LIFECYCLE.filter((row) => row.resumable).map((row) => row.status);

export const ACTIVE_RUN_STATUS_SET = new Set(ACTIVE_RUN_STATUSES);
export const TERMINAL_RUN_STATUS_SET = new Set(TERMINAL_RUN_STATUSES);
export const RESUMABLE_RUN_STATUS_SET = new Set(RESUMABLE_RUN_STATUSES);

/** The run-history Cancel action: live runs except the paused and already-cancelling ones. */
export const CANCELLABLE_RUN_STATUSES = ACTIVE_RUN_STATUSES.filter(
  (status) => status !== "awaiting_input" && status !== "cancel_requested",
);

/** The run-details Cancel action; a paused run cancels instead of answering. */
export const RUN_DETAILS_CANCELLABLE_STATUSES = ACTIVE_RUN_STATUSES.filter(
  (status) => status !== "cancel_requested",
);

/** The run canvas polls while a run is live, except while it waits for operator input. */
export const POLLING_RUN_STATUSES = ACTIVE_RUN_STATUSES.filter(
  (status) => status !== "awaiting_input",
);
