import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { QuotaPolicy } from "@dashboard/types";
import { QuotaRefresherForm, QuotaRefresherSection } from "@/components/settings/quota-refresher-section";

const policy: QuotaPolicy = {
  ping: { antigravity: true, codex: true, claude: true, opencode: true },
  interval_minutes: 30,
  no_ping: { enabled: true, start: "00:00", end: "06:00", timezone: "Asia/Kolkata" },
};

function form(patch: Partial<Parameters<typeof QuotaRefresherForm>[0]> = {}) {
  return renderToStaticMarkup(
    createElement(QuotaRefresherForm, {
      policy, dirty: false, saving: false, error: "", notice: "", onChange: () => undefined, onSave: () => undefined, ...patch,
    }),
  );
}
const saveButton = (html: string) => html.match(/<button[^>]*id="settings-quota-save-btn"[^>]*>/)?.[0] ?? "";
const input = (html: string, id: string) => html.match(new RegExp(`<(?:input|select)[^>]*id="${id}"[^>]*>`))?.[0] ?? "";

describe("Quota Refresher section", () => {
  it("waits for its own load and keeps the anchor the Quota page links to", () => {
    const html = renderToStaticMarkup(createElement(QuotaRefresherSection));
    expect(html).toContain('id="settings-quota-refresher"');
    expect(html).toContain(">Quota Refresher<");
    expect(html).toContain("Loading Quota Refresher settings…");
    expect(html).not.toContain('role="switch"');
    expect(html).not.toContain("settings-quota-save-btn");
  });

  it("shows one accessible switch per provider, reflecting its ping setting", () => {
    const html = form({ policy: { ...policy, ping: { antigravity: false, codex: true, claude: false, opencode: true } } });
    const switches = [...html.matchAll(/<button[^>]*role="switch"[^>]*>/g)].map((m) => m[0]);
    expect(switches).toHaveLength(4);
    expect(switches.map((s) => s.match(/aria-label="([^"]+)"/)?.[1])).toEqual([
      "Codex pings", "Claude pings", "Antigravity pings", "OpenCode pings",
    ]);
    expect(switches.map((s) => s.match(/aria-checked="([^"]+)"/)?.[1])).toEqual(["true", "false", "false", "true"]);
    for (const s of switches) expect(s).toContain('type="button"');
    expect(html).toContain("min-h-[44px]");
    expect(html).toMatch(/Claude pings<\/span><span[^>]*>Off</);
    expect(html).toMatch(/Codex pings<\/span><span[^>]*>On</);
  });

  it("cautions that an OpenCode ping spends real shared allowance, with no stale no-effect note", () => {
    const html = form();
    expect(html).toContain("An OpenCode ping is a real request that spends OpenCode Go allowance, which live sandboxes share.");
    expect(html).not.toMatch(/no effect/i);
    expect(html).not.toContain("not available yet");
  });

  it("shows the ping interval with its range and help text", () => {
    const html = form({ policy: { ...policy, interval_minutes: 45 } });
    const interval = input(html, "settings-quota-interval");
    expect(interval).toContain('type="number"');
    expect(interval).toContain('value="45"');
    expect(interval).toContain('min="5"');
    expect(interval).toContain('max="360"');
    expect(interval).toContain('step="5"');
    expect(html).toContain("Ping interval");
    expect(html).toContain("Scheduled runs check quotas and send eligible pings this often (in steps of 5 minutes).");
    expect(html).toContain(">minutes<");
  });

  it("shows the No-ping period checkbox, times and a timezone select", () => {
    const html = form();
    expect(input(html, "settings-quota-no-ping-enabled")).toContain('type="checkbox"');
    expect(input(html, "settings-quota-no-ping-enabled")).toContain('checked=""');
    expect(input(html, "settings-quota-no-ping-start")).toContain('type="time"');
    expect(input(html, "settings-quota-no-ping-start")).toContain('value="00:00"');
    expect(input(html, "settings-quota-no-ping-end")).toContain('type="time"');
    expect(input(html, "settings-quota-no-ping-end")).toContain('value="06:00"');
    expect(input(html, "settings-quota-no-ping-start")).not.toContain('disabled=""');
    expect(html).toMatch(/<option value="Asia\/Kolkata" selected="">Asia\/Kolkata<\/option>/);
    expect(html).toContain('<option value="UTC">UTC</option>');
    expect(html).toContain("Run Refresher Now ignores it.");
  });

  it("disables the period inputs while the No-ping period is off", () => {
    const html = form({ policy: { ...policy, no_ping: { ...policy.no_ping, enabled: false } } });
    expect(input(html, "settings-quota-no-ping-enabled")).not.toContain("checked");
    for (const id of ["start", "end", "timezone"]) expect(input(html, `settings-quota-no-ping-${id}`)).toContain('disabled=""');
  });

  it("keeps a saved timezone selectable even if the browser does not list it", () => {
    const html = form({ policy: { ...policy, no_ping: { ...policy.no_ping, timezone: "Nowhere/Saved" } } });
    expect(html).toMatch(/<option value="Nowhere\/Saved" selected="">/);
  });

  it("disables Save until something changed and shows unsaved changes", () => {
    const clean = form();
    expect(saveButton(clean)).toContain('disabled=""');
    expect(clean).not.toContain("Unsaved changes");
    const changed = form({ dirty: true });
    expect(saveButton(changed)).not.toContain('disabled=""');
    expect(changed).toContain("Unsaved changes");
    expect(changed).toContain("Save Quota Refresher");
  });

  it("disables Save while saving", () => {
    const html = form({ dirty: true, saving: true });
    expect(saveButton(html)).toContain('disabled=""');
    expect(html).toContain("Saving…");
    expect(html).not.toContain("Unsaved changes");
  });

  it("explains invalid values inline and keeps Save disabled", () => {
    const interval = form({ dirty: true, policy: { ...policy, interval_minutes: 7 } });
    expect(interval).toContain("Must be a multiple of 5 between 5 and 360.");
    expect(input(interval, "settings-quota-interval")).toContain('aria-invalid="true"');
    expect(saveButton(interval)).toContain('disabled=""');

    const empty = form({ dirty: true, policy: { ...policy, interval_minutes: Number.NaN } });
    expect(input(empty, "settings-quota-interval")).toContain('value=""');
    expect(saveButton(empty)).toContain('disabled=""');

    const same = form({ dirty: true, policy: { ...policy, no_ping: { ...policy.no_ping, start: "06:00", end: "06:00" } } });
    expect(same).toContain("Start and end times must differ.");
    expect(saveButton(same)).toContain('disabled=""');

    const valid = form({ dirty: true });
    expect(valid).not.toContain("must differ");
    expect(input(valid, "settings-quota-interval")).toContain('aria-invalid="false"');
  });

  it("shows a server error inline as an alert, and a saved notice once nothing is unsaved", () => {
    const failed = form({ dirty: true, error: "interval_minutes must be between 5 and 360" });
    expect(failed).toMatch(/role="alert"[^>]*>interval_minutes must be between 5 and 360</);
    expect(saveButton(failed)).not.toContain('disabled=""');
    const saved = form({ notice: "Quota Refresher settings saved." });
    expect(saved).toContain("Quota Refresher settings saved.");
    expect(form({ notice: "Quota Refresher settings saved.", dirty: true })).not.toContain("settings saved.");
  });

  it("does not offer the retired Automatic Refresher switch", () => {
    const html = form();
    expect(html).not.toContain("Automatic Refresher");
    expect(html).not.toContain("Quiet hours");
  });
});
