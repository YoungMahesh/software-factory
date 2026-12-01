import { describe, expect, it } from "vitest";
import { QUOTA_PING_PROVIDERS, QuotaPolicySchema } from "../src/index";

const policy = {
  ping: { antigravity: true, codex: true, claude: false, opencode: true },
  interval_minutes: 30,
  no_ping: { enabled: true, start: "00:00", end: "06:00", timezone: "Asia/Kolkata" },
};

describe("Quota Refresher policy contract", () => {
  it("lists the four providers whose pings can be switched, in display order", () => {
    expect([...QUOTA_PING_PROVIDERS]).toEqual(["codex", "claude", "antigravity", "opencode"]);
  });

  it("parses the policy the Factory Backend returns and drops unknown keys", () => {
    expect(QuotaPolicySchema.parse({ ...policy, enabled: true })).toEqual(policy);
  });

  it("rejects state saved before the Quota Refresher had settings", () => {
    expect(QuotaPolicySchema.safeParse(undefined).success).toBe(false);
    expect(QuotaPolicySchema.safeParse({ enabled: true }).success).toBe(false);
  });

  it("rejects malformed settings", () => {
    expect(QuotaPolicySchema.safeParse({ ...policy, interval_minutes: 7.5 }).success).toBe(false);
    expect(QuotaPolicySchema.safeParse({ ...policy, ping: { ...policy.ping, codex: "yes" } }).success).toBe(false);
    expect(QuotaPolicySchema.safeParse({ ...policy, ping: { codex: true } }).success).toBe(false);
    expect(QuotaPolicySchema.safeParse({ ...policy, no_ping: { enabled: true } }).success).toBe(false);
  });
});
