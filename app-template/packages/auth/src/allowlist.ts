/** The message of the HTTP 403 that refuses a sign-up. */
export const SIGNUP_CLOSED_MESSAGE = "Sign-up is closed";

/**
 * Parses `SIGNUP_ALLOWLIST`, a comma-separated list of emails. Entries are
 * trimmed and lowercased, and empty entries are dropped, so a missing, empty or
 * blank value yields an empty list.
 */
export function parseSignupAllowlist(value: string | undefined): string[] {
  return (value ?? "")
    .split(",")
    .map((entry) => entry.trim().toLowerCase())
    .filter(Boolean);
}

/**
 * Whether `email` may sign up. The match is exact and case-insensitive, and an
 * empty allowlist allows nobody: sign-up is closed unless emails are listed.
 */
export function isSignupAllowed(
  email: unknown,
  env: NodeJS.ProcessEnv = process.env,
): boolean {
  if (typeof email !== "string") return false;
  const allowlist = parseSignupAllowlist(env.SIGNUP_ALLOWLIST);
  return allowlist.includes(email.trim().toLowerCase());
}
