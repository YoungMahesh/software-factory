import { z } from "zod";

/** `unchecked` is an imported key that has not been verified against OpenCode yet. */
export const OpenCodeSignInStatusSchema = z.enum(["unchecked", "signed_in", "sign_in_required"]);

/** The saved OpenCode Sign-in. The OpenCode Go API key itself is never part of the view. */
export const OpenCodeSignInSchema = z.object({
  status: OpenCodeSignInStatusSchema,
  /** "…" plus the last four characters of the key. */
  key_hint: z.string(),
  /** True when the key came from the factory environment rather than the dashboard. */
  imported: z.boolean(),
  checked_at: z.string().nullable(),
  detail: z.string().nullable(),
  updated_at: z.string(),
});

export const OpenCodeSignInViewSchema = z.object({ sign_in: OpenCodeSignInSchema.nullable() });

export type OpenCodeSignInStatus = z.infer<typeof OpenCodeSignInStatusSchema>;
export type OpenCodeSignIn = z.infer<typeof OpenCodeSignInSchema>;
export type OpenCodeSignInView = z.infer<typeof OpenCodeSignInViewSchema>;
