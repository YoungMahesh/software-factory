import { describe, expect, it } from "vitest";
import { isSignupAllowed, isSignupOpen, parseSignupAllowlist } from "../src/index.js";

describe("SIGNUP_ALLOWLIST", () => {
  it("parses a comma-separated list, trimmed and lowercased", () => {
    expect(parseSignupAllowlist(" A@Example.com, b@example.com ,,  ")).toEqual([
      "a@example.com",
      "b@example.com",
    ]);
  });

  it("is empty when missing, empty or blank", () => {
    expect(parseSignupAllowlist(undefined)).toEqual([]);
    expect(parseSignupAllowlist("")).toEqual([]);
    expect(parseSignupAllowlist(" , ,")).toEqual([]);
  });

  it("allows only listed emails, ignoring case and surrounding space", () => {
    const env = { SIGNUP_ALLOWLIST: "me@example.com, Friend@Example.com" };
    expect(isSignupAllowed("me@example.com", env)).toBe(true);
    expect(isSignupAllowed("  ME@EXAMPLE.COM ", env)).toBe(true);
    expect(isSignupAllowed("friend@example.com", env)).toBe(true);
    expect(isSignupAllowed("other@example.com", env)).toBe(false);
    // Matching is exact: no domain or substring match.
    expect(isSignupAllowed("me@example.com.evil.test", env)).toBe(false);
    expect(isSignupAllowed("xme@example.com", env)).toBe(false);
  });

  it("lets any email sign up only when SIGNUP_OPEN is true", () => {
    expect(isSignupOpen({ SIGNUP_OPEN: "true" })).toBe(true);
    expect(isSignupOpen({ SIGNUP_OPEN: " TRUE " })).toBe(true);
    expect(isSignupOpen({ SIGNUP_OPEN: "false" })).toBe(false);
    expect(isSignupOpen({ SIGNUP_OPEN: "yes" })).toBe(false);
    expect(isSignupOpen({})).toBe(false);

    const open = { SIGNUP_OPEN: "true" };
    expect(isSignupAllowed("anyone@example.com", open)).toBe(true);
    expect(isSignupAllowed("  Someone@Else.test ", open)).toBe(true);
    expect(isSignupAllowed("not-an-email", open)).toBe(false);
    expect(isSignupAllowed(undefined, open)).toBe(false);

    const notOpen = { SIGNUP_OPEN: "false", SIGNUP_ALLOWLIST: "me@example.com" };
    expect(isSignupAllowed("other@example.com", notOpen)).toBe(false);
  });

  it("allows nobody when the list is empty, and rejects non-strings", () => {
    expect(isSignupAllowed("me@example.com", {})).toBe(false);
    expect(isSignupAllowed("me@example.com", { SIGNUP_ALLOWLIST: "" })).toBe(false);
    const env = { SIGNUP_ALLOWLIST: "me@example.com" };
    expect(isSignupAllowed(undefined, env)).toBe(false);
    expect(isSignupAllowed(42, env)).toBe(false);
  });
});
