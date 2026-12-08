import { z } from "zod";

/** The five token categories T3 Code reports for one usage bucket. */
export const UsageTokenTotalsSchema = z.object({
  input_tokens: z.number().int().nonnegative(),
  cached_input_tokens: z.number().int().nonnegative(),
  cache_creation_tokens: z.number().int().nonnegative(),
  output_tokens: z.number().int().nonnegative(),
  reasoning_tokens: z.number().int().nonnegative(),
});
export type UsageTokenTotals = z.infer<typeof UsageTokenTotalsSchema>;

/** One `(provider, model, day)` bucket in the cached host usage report. */
export const UsageBucketSchema = z.object({
  provider: z.string(),
  model: z.string(),
  day: z.string(),
  totals: UsageTokenTotalsSchema,
  cost_usd: z.number(),
  records: z.number().int().nonnegative(),
  unpriced_records: z.number().int().nonnegative(),
  unpriced_tokens: z.number().int().nonnegative(),
});
export type UsageBucket = z.infer<typeof UsageBucketSchema>;

/** `GET /api/usage/report` and `POST /api/usage/report/refresh` payload. */
export const UsageReportSchema = z.object({
  schema_version: z.number().int(),
  generated_at: z.string(),
  time_zone: z.string(),
  layout: z.string(),
  buckets: z.array(UsageBucketSchema),
});
export type UsageReport = z.infer<typeof UsageReportSchema>;

export const UsageReportResponseSchema = z.object({
  report: UsageReportSchema.nullable(),
});
export type UsageReportResponse = z.infer<typeof UsageReportResponseSchema>;
