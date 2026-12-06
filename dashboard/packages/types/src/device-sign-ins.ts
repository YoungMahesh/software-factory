import { z } from "zod";

export const DeviceSignInStatusSchema = z.enum([
  "connecting", "waiting_for_approval", "ready", "offline", "reauth_required", "unsupported", "error", "removed",
]);
export const DeviceSignInHostSchema = z.object({ environment_id: z.string(), name: z.string() }).strict();
export const DeviceSignInInstanceSchema = z.object({
  instance_id: z.string(), name: z.string(), managed: z.boolean(), signed_in: z.boolean(), account: z.string().nullable(),
}).strict();
export const DeviceSignInAttemptSchema = z.object({
  id: z.string(), instance_id: z.string(), phase: z.string(), authorization_url: z.string().nullable(),
  expires_at: z.string().nullable(), error: z.string().nullable(),
}).strict();
export const DeviceSignInSchema = z.object({
  id: z.string(), environment_id: z.string(), name: z.string(), status: DeviceSignInStatusSchema,
  error: z.string().nullable(), approval_code: z.string().nullable(), access_url: z.string().nullable(),
  instances: z.array(DeviceSignInInstanceSchema), attempt: DeviceSignInAttemptSchema.nullable(),
  revocation_status: z.literal("unverified").nullable(), updated_at: z.string(),
}).strict();
export const DeviceSignInsResponseSchema = z.object({ devices: z.array(DeviceSignInSchema) }).strict();
export const DeviceSignInHostsResponseSchema = z.object({ hosts: z.array(DeviceSignInHostSchema) }).strict();

export type DeviceSignInStatus = z.infer<typeof DeviceSignInStatusSchema>;
export type DeviceSignInHost = z.infer<typeof DeviceSignInHostSchema>;
export type DeviceSignInInstance = z.infer<typeof DeviceSignInInstanceSchema>;
export type DeviceSignInAttempt = z.infer<typeof DeviceSignInAttemptSchema>;
export type DeviceSignIn = z.infer<typeof DeviceSignInSchema>;
