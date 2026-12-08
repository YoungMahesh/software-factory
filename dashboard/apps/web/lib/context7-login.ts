import { z } from "zod";
import { HostConfigItemSchema } from "@dashboard/types";
import { extractApiError } from "@/lib/format";

export const CONTEXT7_LOGIN_PATH = "/api/context7-login";

const PendingSchema = z.object({
  user_code: z.string(),
  verification_uri: z.string(),
  verification_uri_complete: z.string().nullable(),
  expires_at: z.string(),
  interval: z.number().int().positive(),
});

/** The device-flow view: the code to show, and the saved Host Configuration item once approved. */
export const Context7LoginViewSchema = z.object({
  pending: PendingSchema.nullable(),
  connected: z.boolean().optional(),
  item: HostConfigItemSchema.optional(),
});
export type Context7LoginView = z.infer<typeof Context7LoginViewSchema>;

async function request(path: string, init: RequestInit = {}): Promise<Context7LoginView> {
  const response = await fetch(path, { cache: "no-store", ...init });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return Context7LoginViewSchema.parse(await response.json());
}

export async function loadContext7Login(signal?: AbortSignal): Promise<Context7LoginView> {
  return request(CONTEXT7_LOGIN_PATH, { signal });
}

/** Register this Factory once and start a device flow; the returned view holds the code to approve. */
export async function startContext7Login(): Promise<Context7LoginView> {
  return request(CONTEXT7_LOGIN_PATH, { method: "POST" });
}

/** Poll the pending flow; an approved flow stores the API key and returns `connected: true`. */
export async function pollContext7Login(): Promise<Context7LoginView> {
  return request(`${CONTEXT7_LOGIN_PATH}/poll`, { method: "POST" });
}

export async function cancelContext7Login(): Promise<Context7LoginView> {
  return request(CONTEXT7_LOGIN_PATH, { method: "DELETE" });
}
