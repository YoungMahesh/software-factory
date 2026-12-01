import { z } from "zod";

export const CredentialsTransferResultSchema = z.object({
  items: z.array(z.object({
    id: z.string(), kind: z.string(), label: z.string(),
    outcome: z.enum(["added", "replaced", "unchanged", "skipped", "failed"]),
    detail: z.string().nullable(),
  })),
  warnings: z.array(z.string()),
});
export type CredentialsTransferResult = z.infer<typeof CredentialsTransferResultSchema>;
