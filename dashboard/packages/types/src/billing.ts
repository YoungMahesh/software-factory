import { z } from "zod";

export const WorkspaceCreditEstimateSchema = z.object({
  workspace_name: z.string().nullable(),
  profiles: z.array(z.string()),
  cycle_start: z.string().datetime({ offset: true }),
  cycle_end: z.string().datetime({ offset: true }),
  allowance_usd: z.number().finite().nonnegative(),
  estimated_used_usd: z.number().finite().nonnegative().nullable(),
  estimated_remaining_usd: z.number().finite().nonnegative().nullable(),
  fetched_at: z.string().datetime({ offset: true }).nullable(),
  stale: z.boolean(),
  error: z.string().nullable(),
});
export type WorkspaceCreditEstimate = z.infer<typeof WorkspaceCreditEstimateSchema>;

export const BillingSummaryResponseSchema = z.object({
  cycle_start: z.string().datetime({ offset: true }),
  cycle_end: z.string().datetime({ offset: true }),
  workspaces: z.array(WorkspaceCreditEstimateSchema),
});
export type BillingSummaryResponse = z.infer<typeof BillingSummaryResponseSchema>;
