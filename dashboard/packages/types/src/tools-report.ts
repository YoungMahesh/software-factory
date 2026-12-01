import { z } from "zod";

export const ToolStatusSchema = z.enum(["ok", "warn", "missing", "unsupported"]);
export type ToolStatus = z.infer<typeof ToolStatusSchema>;

/** One tool the Local Factory runner checked at startup (ADR 0131, decision 4). */
export const ToolEntrySchema = z.object({
  name: z.string(),
  tier: z.enum(["required", "provisioned", "detected"]),
  status: ToolStatusSchema,
  detail: z.string(),
  hint: z.string().optional(),
});
export type ToolEntry = z.infer<typeof ToolEntrySchema>;

/** `/api/host-config/tools`: `available` is false on a Factory Host and when no report was saved. */
export const ToolsReportSchema = z.object({
  available: z.boolean(),
  generated_at: z.string().nullable(),
  tools: z.array(ToolEntrySchema),
});
export type ToolsReport = z.infer<typeof ToolsReportSchema>;
