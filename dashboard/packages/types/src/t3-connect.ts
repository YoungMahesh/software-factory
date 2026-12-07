import { z } from "zod";

export const T3ConnectLinkStatusSchema = z.enum(["linked", "linking", "unlinking", "unlinked", "capacity", "error"]);
export const T3ConnectLinkSchema = z.object({
  sandbox_id: z.string(),
  profile: z.string().nullable(),
  name: z.string().nullable(),
  status: T3ConnectLinkStatusSchema,
  desired: z.boolean(),
  error_code: z.string().nullable(),
  error: z.string().nullable(),
  updated_at: z.string(),
});
export type T3ConnectLink = z.infer<typeof T3ConnectLinkSchema>;
export type T3ConnectLinkStatus = T3ConnectLink["status"];

export const T3ConnectDeviceSourceSchema = z.enum(["factory_sandbox", "external_host"]);
export const T3ConnectDeviceSchema = z.object({
  environment_id: z.string(), name: z.string(), linked_at: z.string().nullable(), source: T3ConnectDeviceSourceSchema,
  sandbox_id: z.string().nullable(), profile: z.string().nullable(), link_status: T3ConnectLinkStatusSchema.nullable(),
  endpoint_kind: z.string().nullable().optional(),
});
export type T3ConnectDevice = z.infer<typeof T3ConnectDeviceSchema>;
export type T3ConnectDeviceSource = z.infer<typeof T3ConnectDeviceSourceSchema>;
export const T3ConnectCapacitySchema = z.object({
  registered_count: z.number().int().nonnegative(), occupied_slots: z.number().int().nonnegative().nullable(), max_slots: z.number().int().nonnegative().nullable(),
  plan: z.enum(["free", "pro", "premier", "override"]).nullable(), usage_known: z.boolean(), limit_known: z.boolean(), note: z.string().nullable().optional(),
});
export type T3ConnectCapacity = z.infer<typeof T3ConnectCapacitySchema>;
export const T3ConnectDevicesResponseSchema = z.object({ devices: z.array(T3ConnectDeviceSchema), capacity: T3ConnectCapacitySchema, fetched_at: z.string() });
export type T3ConnectDevicesResponse = z.infer<typeof T3ConnectDevicesResponseSchema>;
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
export const T3ConnectDeviceRemovalResponseSchema = z.object({
  removed_environment_id: z.string(), source: T3ConnectDeviceSourceSchema, sandbox_id: z.string().nullable(),
  account: T3ConnectViewSchema, inventory: T3ConnectDevicesResponseSchema.nullable(), inventory_error: z.string().nullable().optional(),
});
export type T3ConnectDeviceRemovalResponse = z.infer<typeof T3ConnectDeviceRemovalResponseSchema>;
