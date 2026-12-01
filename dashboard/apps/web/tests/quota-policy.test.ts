import { afterEach, describe, expect, it, vi } from "vitest";
import type { QuotaPolicy } from "@dashboard/types";
import { formatDate } from "@/lib/format";
import {
  hasErrors,
  loadQuotaPolicy,
  noPingLabel,
  nextScheduledText,
  pingProviders,
  policiesEqual,
  policyLine,
  policyRequestBody,
  saveQuotaPolicy,
  settingChangeSummary,
  timeZoneOptions,
  validatePolicy,
} from "@/lib/quota-policy";

const policy: QuotaPolicy = {
  ping: { antigravity: true, codex: true, claude: true, opencode: true },
  interval_minutes: 30,
  no_ping: { enabled: true, start: "00:00", end: "06:00", timezone: "Asia/Kolkata" },
};
const withInterval = (interval_minutes: number): QuotaPolicy => ({ ...policy, interval_minutes });
const withPeriod = (patch: Partial<QuotaPolicy["no_ping"]>): QuotaPolicy => ({ ...policy, no_ping: { ...policy.no_ping, ...patch } });

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Quota Refresher validation mirrors the Factory Backend", () => {
  it("accepts the defaults and a period that wraps midnight", () => {
    expect(validatePolicy(policy)).toEqual({});
    expect(hasErrors(validatePolicy(withPeriod({ start: "22:00", end: "06:00" })))).toBe(false);
    expect(hasErrors(validatePolicy(withPeriod({ start: "00:00", end: "23:59", timezone: "UTC" })))).toBe(false);
  });

  it("allows only multiples of 5 from 5 to 360 minutes", () => {
    for (const ok of [5, 10, 30, 360]) expect(validatePolicy(withInterval(ok)).interval).toBeUndefined();
    for (const bad of [7, 4, 0, -5, 361, 365, 30.5, Number.NaN]) {
      expect(validatePolicy(withInterval(bad)).interval).toBe("Must be a multiple of 5 between 5 and 360.");
    }
  });

  it("requires different start and end times only while the period is enabled", () => {
    expect(validatePolicy(withPeriod({ start: "06:00", end: "06:00" })).period).toBe("Start and end times must differ.");
    expect(validatePolicy(withPeriod({ enabled: false, start: "06:00", end: "06:00" }))).toEqual({});
  });

  it("requires HH:MM times between 00:00 and 23:59", () => {
    for (const bad of ["", "6:00", "24:00", "12:60", "12:00:30", "noon"]) {
      expect(validatePolicy(withPeriod({ start: bad })).start).toBe("Choose a start time.");
      expect(validatePolicy(withPeriod({ end: bad })).end).toBe("Choose an end time.");
    }
    expect(validatePolicy(withPeriod({ start: "", end: "" })).period).toBeUndefined();
  });

  it("requires a real timezone", () => {
    for (const zone of ["UTC", "Asia/Kolkata", "America/New_York"]) expect(validatePolicy(withPeriod({ timezone: zone })).timezone).toBeUndefined();
    for (const zone of ["", "  ", "Mars/Olympus"]) expect(validatePolicy(withPeriod({ timezone: zone })).timezone).toBe("Choose a timezone.");
  });
});

describe("timezone choices", () => {
  it("always offers Asia/Kolkata and UTC, sorted without duplicates, plus a saved zone", () => {
    const zones = timeZoneOptions("Nowhere/Saved");
    expect(zones).toContain("Asia/Kolkata");
    expect(zones).toContain("UTC");
    expect(zones).toContain("Nowhere/Saved");
    expect(zones).toEqual([...new Set(zones)].sort());
  });

  it("falls back to a short list when the browser cannot list timezones", () => {
    vi.spyOn(Intl, "supportedValuesOf").mockImplementation(() => { throw new RangeError("unsupported"); });
    const zones = timeZoneOptions();
    expect(zones).toEqual(expect.arrayContaining(["UTC", "Asia/Kolkata", "Europe/London", "America/New_York"]));
    expect(zones.length).toBeLessThan(30);
  });
});

describe("policy summaries", () => {
  it("compares every setting", () => {
    expect(policiesEqual(policy, structuredClone(policy))).toBe(true);
    expect(policiesEqual(policy, { ...policy, ping: { ...policy.ping, opencode: false } })).toBe(false);
    expect(policiesEqual(policy, withInterval(31))).toBe(false);
    expect(policiesEqual(policy, withPeriod({ enabled: false }))).toBe(false);
    expect(policiesEqual(policy, withPeriod({ start: "01:00" }))).toBe(false);
    expect(policiesEqual(policy, withPeriod({ end: "07:00" }))).toBe(false);
    expect(policiesEqual(policy, withPeriod({ timezone: "UTC" }))).toBe(false);
  });

  it("describes the schedule in one line", () => {
    expect(noPingLabel(policy)).toBe("00:00-06:00 Asia/Kolkata");
    expect(noPingLabel(withPeriod({ enabled: false }))).toBe("Off");
    expect(policyLine(policy)).toBe("Every 30 minutes · No-ping period 00:00-06:00 Asia/Kolkata · Weekly guard 3%");
    expect(policyLine({ ...withInterval(360), no_ping: { ...policy.no_ping, enabled: false } }))
      .toBe("Every 360 minutes · No-ping period Off · Weekly guard 3%");
  });

  it("splits providers into pings on and off in display order", () => {
    expect(pingProviders(policy)).toEqual({ on: ["Codex", "Claude", "Antigravity", "OpenCode"], off: [] });
    expect(pingProviders({ ...policy, ping: { antigravity: false, codex: true, claude: false, opencode: true } }))
      .toEqual({ on: ["Codex", "OpenCode"], off: ["Claude", "Antigravity"] });
  });

  it("words a settings-history row, including rows saved before settings existed", () => {
    expect(settingChangeSummary({ summary: "Codex pings off; interval 60 min" })).toBe("Codex pings off; interval 60 min");
    expect(settingChangeSummary({ enabled: false })).toBe("Automatic Refresher turned off");
    expect(settingChangeSummary({ enabled: true })).toBe("Automatic Refresher turned on");
    expect(settingChangeSummary({ summary: " " })).toBe("Settings changed");
    expect(settingChangeSummary({})).toBe("Settings changed");
  });

  it("shows the next scheduled run or that it is due at the next check", () => {
    const now = Date.parse("2026-12-01T10:00:00Z");
    expect(nextScheduledText("2026-12-01T10:30:00Z", now)).toBe(formatDate("2026-12-01T10:30:00Z"));
    for (const due of [null, undefined, "not a date", "2026-12-01T09:59:00Z", "2026-12-01T10:00:00Z"]) {
      expect(nextScheduledText(due, now)).toBe("Due at the next scheduler check");
    }
  });
});

const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("loading and saving the policy", () => {
  it("loads the policy from GET /api/quotas and ignores legacy fields", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ enabled: false, policy, settings_history: [{ enabled: true }] }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(loadQuotaPolicy()).resolves.toEqual(policy);
    expect(fetchMock).toHaveBeenCalledWith("/api/quotas", { cache: "no-store" });
  });

  it("says so when the Factory Backend reports no policy yet", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ enabled: true, profiles: [] })));
    await expect(loadQuotaPolicy()).rejects.toThrow("This Factory Backend does not report Quota Refresher settings.");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ policy: { interval_minutes: 30 } })));
    await expect(loadQuotaPolicy()).rejects.toThrow("does not report Quota Refresher settings");
  });

  it("sends the full policy to PUT /api/quotas/policy and returns what was stored", async () => {
    const stored = { ...policy, interval_minutes: 60 };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ policy: stored, settings_history: [] }));
    vi.stubGlobal("fetch", fetchMock);
    const edited = { ...policy, interval_minutes: 60, ping: { ...policy.ping, codex: false }, extra: "dropped" } as QuotaPolicy;
    await expect(saveQuotaPolicy(edited)).resolves.toEqual(stored);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/quotas/policy");
    expect(init.method).toBe("PUT");
    expect(init.headers).toEqual({ "Content-Type": "application/json" });
    expect(JSON.parse(init.body)).toEqual({
      ping: { antigravity: true, codex: false, claude: true, opencode: true },
      interval_minutes: 60,
      no_ping: { enabled: true, start: "00:00", end: "06:00", timezone: "Asia/Kolkata" },
    });
    expect(policyRequestBody(edited)).not.toHaveProperty("extra");
  });

  it("surfaces the server's reason for a rejected save", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "interval_minutes must be between 5 and 360" }, 422)));
    await expect(saveQuotaPolicy(withInterval(30))).rejects.toThrow("interval_minutes must be between 5 and 360");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: [
      { loc: ["body", "interval_minutes"], msg: "Input should be at least 5", type: "greater_than_equal" },
      { loc: ["body", "no_ping", "start"], msg: "Invalid time", type: "value_error" },
    ] }, 422)));
    await expect(saveQuotaPolicy(withInterval(30))).rejects.toThrow("Input should be at least 5; Invalid time");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("boom", { status: 500 })));
    await expect(saveQuotaPolicy(withInterval(30))).rejects.toThrow("Server error (500)");
  });

  it("reports a failed load with the server's reason", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "Control plane unavailable" }, 502)));
    await expect(loadQuotaPolicy()).rejects.toThrow("Control plane unavailable");
  });
});
