import { OpenCodeSignInViewSchema, type OpenCodeSignInView } from "@dashboard/types";
import { extractApiError } from "@/lib/format";

export const OPENCODE_ADMIN_PATH = "/api/opencode-admin";
export const OPENCODE_CONSOLE_URL = "https://opencode.ai/console";

/** Send one request to the OpenCode Sign-in API. A failure throws the server's `detail` as an Error. */
async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const response = await fetch(path, { cache: "no-store", ...init });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return response;
}

async function viewOf(response: Response): Promise<OpenCodeSignInView> {
  return OpenCodeSignInViewSchema.parse(await response.json());
}

export async function loadOpenCodeSignIn(signal?: AbortSignal): Promise<OpenCodeSignInView> {
  return viewOf(await request(OPENCODE_ADMIN_PATH, { signal }));
}

/** Verify and save an OpenCode Go API key. Rejected keys (422), missing subscriptions (409) and outages (503) throw. */
export async function saveOpenCodeKey(key: string): Promise<OpenCodeSignInView> {
  return viewOf(await request(OPENCODE_ADMIN_PATH, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key: key.trim() }),
  }));
}

export async function checkOpenCodeSignIn(): Promise<OpenCodeSignInView> {
  return viewOf(await request(`${OPENCODE_ADMIN_PATH}/check`, { method: "POST" }));
}

/** Forget the saved key locally. It is not revoked at OpenCode. */
export async function removeOpenCodeSignIn(): Promise<void> {
  await request(OPENCODE_ADMIN_PATH, { method: "DELETE" });
}
