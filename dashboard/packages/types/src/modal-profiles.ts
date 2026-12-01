import { z } from "zod";

/**
 * One stored Modal Profile as `/api/host-config/modal-profiles` returns it (ADR 0130, decision 15).
 * The token ID and secret are write-only: only masked hints come back.
 */
export const StoredModalProfileSchema = z.object({
  name: z.string(),
  environment: z.string(),
  default: z.boolean(),
  source: z.enum(["imported", "saved"]),
  token_id_hint: z.string(),
  token_secret_hint: z.string(),
  updated_at: z.string(),
});
export type StoredModalProfile = z.infer<typeof StoredModalProfileSchema>;

export const StoredModalProfilesViewSchema = z.object({
  profiles: z.array(StoredModalProfileSchema),
  default: z.string().nullable(),
});
export type StoredModalProfilesView = z.infer<typeof StoredModalProfilesViewSchema>;
