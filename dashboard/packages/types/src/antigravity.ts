import { z } from "zod";

export const AntigravityAttemptSchema = z.object({
  id: z.string(),
  status: z.enum(["starting", "waiting", "completing", "success", "error", "cancelled", "expired"]),
  authorization_url: z.string().url().nullable(),
  expires_at: z.number(),
  error: z.string().nullable(),
});

export const AntigravityAccountSchema = z.object({
  id: z.string(),
  name: z.string(),
  instance_id: z.string(),
  email: z.string().nullable(),
  signed_in: z.boolean(),
  sign_in_required: z.boolean(),
  attempt: AntigravityAttemptSchema.nullable(),
});

export const AntigravityAccountsSchema = z.object({ accounts: z.array(AntigravityAccountSchema) });
export type AntigravityAccount = z.infer<typeof AntigravityAccountSchema>;
