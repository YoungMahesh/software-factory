import { z } from "zod";

export const T3ConnectLinkSchema = z.object({
  sandbox_id: z.string(),
  profile: z.string().nullable(),
  name: z.string().nullable(),
  status: z.enum(["linked", "linking", "unlinking", "unlinked", "capacity", "error"]),
  desired: z.boolean(),
  error_code: z.string().nullable(),
  error: z.string().nullable(),
  updated_at: z.string(),
});
export type T3ConnectLink = z.infer<typeof T3ConnectLinkSchema>;
export type T3ConnectLinkStatus = T3ConnectLink["status"];

export const T3ConnectViewSchema = z.object({
  status: z.enum(["signed_out", "signed_in", "disconnect_pending", "reauth_required"]),
  account: z.object({ user_id: z.string(), email: z.string().nullable().optional() }).nullable(),
  attempt: z.object({
    id: z.string(),
    status: z.enum(["pending", "success", "cancelled", "expired", "error"]),
    verification_url: z.string().nullable(),
    user_code: z.string().nullable(),
    expires_at: z.string().nullable(),
    error: z.string().nullable(),
  }).nullable(),
  links: z.array(T3ConnectLinkSchema),
});
export type T3ConnectView = z.infer<typeof T3ConnectViewSchema>;
export type T3ConnectStatus = T3ConnectView["status"];
