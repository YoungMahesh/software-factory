import {
  DeviceSignInHostsResponseSchema,
  DeviceSignInSchema,
  DeviceSignInsResponseSchema,
  type DeviceSignIn,
  type DeviceSignInHost,
} from "@dashboard/types";
import { extractApiError } from "@/lib/format";

const BASE = "/api/device-sign-ins";

async function request<T>(path: string, schema: { parse(value: unknown): T }, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, { cache: "no-store", ...init });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return schema.parse(await response.json());
}

export const deviceSignInsApi = {
  list: (signal?: AbortSignal) => request("", DeviceSignInsResponseSchema, { signal }),
  discover: (signal?: AbortSignal) => request("/hosts", DeviceSignInHostsResponseSchema, { signal }),
  enroll: (environment_id: string) => request("", DeviceSignInSchema, json("POST", { environment_id })),
  refresh: (id: string) => request(`/${encodeURIComponent(id)}/refresh`, DeviceSignInSchema, json("POST", {})),
  login: (id: string, instance_id: string, replace = false) => request(`/${encodeURIComponent(id)}/login`, DeviceSignInSchema, json("POST", { instance_id, ...(replace ? { replace: true } : {}) })),
  complete: (id: string, attempt_id: string, callback_url: string) => request(`/${encodeURIComponent(id)}/complete`, DeviceSignInSchema, json("POST", { attempt_id, callback_url })),
  cancel: (id: string, attempt_id: string) => request(`/${encodeURIComponent(id)}/cancel`, DeviceSignInSchema, json("POST", { attempt_id })),
  signOut: (id: string, instance_id: string) => request(`/${encodeURIComponent(id)}/sign-out`, DeviceSignInSchema, json("POST", { instance_id, confirmed: true })),
  remove: (id: string) => request(`/${encodeURIComponent(id)}`, DeviceSignInSchema, { method: "DELETE" }),
};

function json(method: string, value: object): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) };
}

export type DeviceSignInsApi = typeof deviceSignInsApi;
export type { DeviceSignIn, DeviceSignInHost };
