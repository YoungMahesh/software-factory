import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  ProviderManifestSchema,
  QUOTA_PING_PROVIDERS,
  QuotaPolicySchema,
  type ClaudeSignInView,
  type CodexSignInView,
  type QuotaPolicy,
} from "@dashboard/types";
import { ClaudeSignInCard } from "@/components/claude-sign-in-card";
import { CodexSignInCard } from "@/components/codex-sign-in-card";
import { HostSignInsPage } from "@/components/host-sign-ins-page";
import { LaunchResultModal } from "@/components/modals/launch-result-modal";
import { LaunchSignInPreview } from "@/components/modals/launch-sign-in-preview";
import { QuotaRefresherForm } from "@/components/settings/quota-refresher-section";
import { createDashboard } from "@/lib/dashboard";
import {
  AUTOMATION_PROVIDERS,
  PROVIDER_LABELS as AUTOMATION_PROVIDER_LABELS,
} from "@/lib/dashboard/automations";
import {
  HOST_SIGN_IN_PROVIDER_LABELS,
  HOST_SIGN_IN_PROVIDERS,
  type HostSignInEntry,
} from "@/lib/dashboard/host-sign-ins";
import { signInPreviewScope } from "@/lib/launch-sign-in-preview";
import {
  policyRequestBody,
  QUOTA_PROVIDER_LABELS,
  QUOTA_PROVIDERS,
} from "@/lib/quota-policy";
import { usageProviderLabel } from "@/lib/usage";
import { renderWithDashboard } from "./support/render";

const webRoot = path.resolve(import.meta.dirname, "..");
const readWebFile = (relativePath: string) => readFileSync(path.join(webRoot, relativePath), "utf8");

const manifest = ProviderManifestSchema.parse(
  JSON.parse(readFileSync(new URL("./fixtures/provider-manifest.json", import.meta.url), "utf8")),
);

function collectSourceFiles(relativeDir: string): string[] {
  const root = path.join(webRoot, relativeDir);
  let entries;
  try {
    entries = readdirSync(root, { withFileTypes: true });
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") return [];
    throw error;
  }
  const files: string[] = [];
  for (const entry of entries) {
    const rel = path.posix.join(relativeDir, entry.name);
    if (entry.isDirectory()) files.push(...collectSourceFiles(rel));
    else if (entry.name.endsWith(".ts") || entry.name.endsWith(".tsx")) files.push(rel);
  }
  return files;
}

describe("Derived quota provider lists and labels agree with the Provider manifest", () => {
  const quotaEntries = manifest.filter((entry) => entry.quota);
  const quotaIds = quotaEntries.map((entry) => entry.id);

  it("derives QUOTA_PROVIDERS, QUOTA_PROVIDER_LABELS, and policyRequestBody ping keys from quota-capable entries", () => {
    expect(QUOTA_PROVIDERS).toEqual(quotaIds);
    expect(QUOTA_PROVIDER_LABELS).toEqual(
      Object.fromEntries(quotaEntries.map((entry) => [entry.id, entry.title])),
    );

    const policy: QuotaPolicy = {
      ping: Object.fromEntries(quotaEntries.map((entry, idx) => [entry.id, idx % 2 === 0])) as QuotaPolicy["ping"],
      interval_minutes: 30,
      no_ping: { enabled: true, start: "00:00", end: "06:00", timezone: "Asia/Kolkata" },
    };
    const body = policyRequestBody(policy);
    expect(Object.keys(body.ping)).toEqual(quotaIds);
    expect(body.ping).toEqual(policy.ping);
  });

  it("pins @dashboard/types QUOTA_PING_PROVIDERS and QuotaPolicySchema ping keys to the manifest", () => {
    expect([...QUOTA_PING_PROVIDERS]).toEqual(quotaIds);
    expect(Object.keys(QuotaPolicySchema.shape.ping.shape).sort()).toEqual([...quotaIds].sort());
  });

  it("renders QuotaRefresherForm ping switches in QUOTA_PROVIDERS order with manifest titles", () => {
    const policy: QuotaPolicy = {
      ping: Object.fromEntries(quotaEntries.map((entry, idx) => [entry.id, idx % 2 === 0])) as QuotaPolicy["ping"],
      interval_minutes: 30,
      no_ping: { enabled: true, start: "00:00", end: "06:00", timezone: "Asia/Kolkata" },
    };
    const html = renderToStaticMarkup(
      createElement(QuotaRefresherForm, {
        policy,
        dirty: false,
        saving: false,
        error: "",
        notice: "",
        onChange: () => undefined,
        onSave: () => undefined,
      }),
    );
    const switches = [...html.matchAll(/<button[^>]*role="switch"[^>]*>/g)].map((m) => m[0]);
    expect(switches.map((s) => s.match(/aria-label="([^"]+)"/)?.[1])).toEqual(
      quotaEntries.map((entry) => `${entry.title} pings`),
    );
  });
});

describe("Derived automation provider lists and labels agree with the Provider manifest", () => {
  const automationEntries = manifest.filter((entry) => entry.automation);

  it("derives AUTOMATION_PROVIDERS and PROVIDER_LABELS from automation-capable entries", () => {
    expect(AUTOMATION_PROVIDERS).toEqual(automationEntries.map((entry) => entry.id));
    expect(AUTOMATION_PROVIDER_LABELS).toEqual(
      Object.fromEntries(automationEntries.map((entry) => [entry.id, entry.title])),
    );
  });
});

describe("Derived usage labels and sign-in card titles agree with the Provider manifest", () => {
  it("labels every manifest Provider via usageProviderLabel and falls back safely for unknown and prototype keys", () => {
    for (const entry of manifest) {
      expect(usageProviderLabel(entry.id)).toBe(entry.title);
    }
    for (const key of ["custom", "toString", "valueOf", "constructor", "__proto__"]) {
      expect(usageProviderLabel(key)).toBe(key);
    }
  });

  it("renders manifest titles on CodexSignInCard and ClaudeSignInCard", () => {
    const codexTitle = manifest.find((entry) => entry.id === "codex")?.title;
    const claudeTitle = manifest.find((entry) => entry.id === "claude")?.title;
    expect(codexTitle).toBeTruthy();
    expect(claudeTitle).toBeTruthy();

    const now = Date.parse("2026-12-01T12:00:00Z");
    const codexRow: CodexSignInView = {
      profile: "A",
      role: "sandbox",
      saved_login: false,
      state: "available",
      owner: null,
      account: null,
      last_login_at: null,
      attempt: null,
    };
    const claudeRow: ClaudeSignInView = {
      profile: "A",
      role: "sandbox",
      saved_login: false,
      state: "available",
      owner: null,
      account: null,
      last_login_at: null,
      attempt: null,
    };

    const codexHtml = renderToStaticMarkup(
      createElement(CodexSignInCard, { row: codexRow, busy: false, now, act: async () => true }),
    );
    const claudeHtml = renderToStaticMarkup(
      createElement(ClaudeSignInCard, { row: claudeRow, busy: false, now, act: async () => true }),
    );
    expect(codexHtml).toContain(`${codexTitle} Sign-in A`);
    expect(claudeHtml).toContain(`${claudeTitle} Sign-in A`);
  });
});

describe("Derived host sign-in provider lists and labels agree with the Provider manifest", () => {
  const hostEntries = ["codex", "claude"].map((id) => {
    const entry = manifest.find((item) => item.id === id);
    if (!entry) throw new Error(`Missing ${id} in provider manifest`);
    return entry;
  });

  it("derives HOST_SIGN_IN_PROVIDERS and HOST_SIGN_IN_PROVIDER_LABELS from the manifest titles", () => {
    expect(HOST_SIGN_IN_PROVIDERS).toEqual(["codex", "claude"]);
    expect(HOST_SIGN_IN_PROVIDER_LABELS).toEqual(
      Object.fromEntries(hostEntries.map((entry) => [entry.id, entry.title])),
    );
  });

  it("renders the HostSignInsPage provider options and card provider labels from manifest titles", () => {
    const rows: HostSignInEntry[] = [
      { id: "h1", provider: "codex", name: "Host Codex", ready: true, account: "codex@example.com", busy: false },
      { id: "h2", provider: "claude", name: "Host Claude", ready: false, busy: false },
    ];
    const html = renderWithDashboard(
      createElement(HostSignInsPage),
      createDashboard({ initial: { hostSignIns: { rows } } }),
    );
    const selectMatch = html.match(/<select[^>]*id="host-provider"[^>]*>([\s\S]*?)<\/select>/);
    expect(selectMatch).not.toBeNull();
    const options = [...selectMatch![1].matchAll(/<option value="([^"]+)"[^>]*>([^<]+)<\/option>/g)].map((m) => [
      m[1],
      m[2],
    ]);
    expect(options).toEqual(hostEntries.map((entry) => [entry.id, entry.title]));
    for (const entry of hostEntries) {
      expect(html).toContain(`${entry.title} · Factory Host`);
    }
  });
});

describe("Derived launch sign-in preview and result modal labels agree with the Provider manifest", () => {
  it("renders LaunchSignInPreview provider titles from the manifest in claude, codex order", () => {
    const claudeTitle = manifest.find((entry) => entry.id === "claude")?.title;
    const codexTitle = manifest.find((entry) => entry.id === "codex")?.title;
    expect(claudeTitle).toBeTruthy();
    expect(codexTitle).toBeTruthy();

    const html = renderToStaticMarkup(
      createElement(LaunchSignInPreview, {
        view: {
          scope: signInPreviewScope("alpha"),
          loading: false,
          error: "",
          preview: {
            claude: { configured: true, label: "A", saved_login: true, account: "a@example.com", fingerprint: "c1" },
            codex: { configured: true, label: "C", saved_login: false, account: null, fingerprint: "x1" },
          },
        },
        profile: "alpha",
        disabled: false,
        onRefresh: () => undefined,
      }),
    );
    const labels = [...html.matchAll(/<dt[^>]*>([\s\S]*?)<\/dt>/g)].map((m) => m[1]);
    expect(labels).toEqual([`${claudeTitle} · Sign-in A`, `${codexTitle} · Sign-in C`]);
  });

  it("renders LaunchResultModal provider sign-in labels from the manifest titles", () => {
    const codexTitle = manifest.find((entry) => entry.id === "codex")?.title;
    const claudeTitle = manifest.find((entry) => entry.id === "claude")?.title;
    expect(codexTitle).toBeTruthy();
    expect(claudeTitle).toBeTruthy();

    const html = renderToStaticMarkup(
      createElement(LaunchResultModal, {
        result: {
          sandbox_id: "sb-1",
          app_name: "demo",
          sandbox_name: "demo-1",
          t3_port: 3000,
          codex_profile: "A",
          claude_profile: null,
          t3_persist: false,
          cloudflare_enabled: true,
          sops_enabled: false,
          is_vm: false,
        },
        logs: [],
        onClose: () => undefined,
        onViewSandboxes: () => undefined,
        onToast: () => undefined,
      }),
    );
    expect(html).toContain(`${codexTitle} Sign-in`);
    expect(html).toContain(`${claudeTitle} Sign-in`);
  });
});

describe("Provider modules remain server-safe and free of duplicate label maps", () => {
  const serverSafeModules = [
    "lib/provider-ui.ts",
    "lib/quota-policy.ts",
    "lib/dashboard/automations.ts",
    "lib/dashboard/host-sign-ins.ts",
    "lib/usage.ts",
  ];

  it.each(serverSafeModules)("%s has no client directive and no react or component imports", (filePath) => {
    const source = readWebFile(filePath);
    expect(source).not.toMatch(/^\s*["']use client["'];?/m);
    expect(source).not.toMatch(
      /(?:from|import|require\s*\()\s*["'](?:react(?:-dom)?(?:\/[^"']*)?|@\/components\/[^"']*)["']/,
    );
  });

  it("keeps provider label maps declared only in lib/provider-ui.ts and removes hardcoded lists/labels in derived sites", () => {
    const allFiles = ["app", "hooks", "lib", "components"].flatMap(collectSourceFiles);
    const providerId = /(?:codex|claude|antigravity|opencode)/.source;
    const providerTitle = /(?:Codex|Claude|Antigravity|OpenCode)/.source;
    const duplicateLabelPatterns: Array<[string, RegExp]> = [
      [
        "provider label map literal",
        new RegExp(`(?:\\{|,)\\s*["']?${providerId}["']?\\s*:\\s*["']${providerTitle}["']`),
      ],
      [
        "ternary/equality provider label mapping",
        new RegExp(
          `(?:(?:===|!==|==|!=)\\s*["']${providerId}["']|["']${providerId}["']\\s*(?:===|!==|==|!=))\\s*\\?[^;{}]*["']${providerTitle}["']`,
        ),
      ],
      [
        "switch/case provider label mapping",
        new RegExp(`\\bcase\\s+["']${providerId}["']\\s*:\\s*\\{?[^;{}]*["']${providerTitle}["']`),
      ],
      [
        "hardcoded provider <option>",
        new RegExp(
          `<option\\b[^>]*\\bvalue=["']${providerId}["'][^>]*>\\s*(?:\\{\\s*["'])?${providerTitle}(?:["']\\s*\\})?\\s*<\\/option>`,
        ),
      ],
    ];

    for (const filePath of allFiles) {
      if (filePath === "lib/provider-ui.ts") continue;
      const source = readWebFile(filePath);
      for (const [kind, pattern] of duplicateLabelPatterns) {
        expect(source, `unexpected ${kind} in ${filePath}`).not.toMatch(pattern);
      }
    }

    const quotaSource = readWebFile("lib/quota-policy.ts");
    expect(quotaSource).not.toMatch(/QUOTA_PROVIDER_LABELS[^=]*=\s*\{/);
    expect(quotaSource).not.toMatch(/\bping\s*:\s*\{/);

    const automationsSource = readWebFile("lib/dashboard/automations.ts");
    expect(automationsSource).not.toMatch(/AUTOMATION_PROVIDERS[^=]*=\s*\[/);
    expect(automationsSource).not.toMatch(/PROVIDER_LABELS[^=]*=\s*\{/);

    const hostSignInsSource = readWebFile("lib/dashboard/host-sign-ins.ts");
    expect(hostSignInsSource).not.toMatch(/HOST_SIGN_IN_PROVIDER_LABELS[^=]*=\s*\{/);

    const usageSource = readWebFile("lib/usage.ts");
    expect(usageSource).not.toMatch(/\bPROVIDER_LABELS\b/);

    expect(readWebFile("components/codex-sign-in-card.tsx")).not.toMatch(/\bproviderLabel\s*=\s*["']/);
    expect(readWebFile("components/claude-sign-in-card.tsx")).not.toMatch(/\bproviderLabel\s*=\s*["']/);
    expect(readWebFile("components/settings/quota-refresher-section.tsx")).not.toMatch(/\bQUOTA_PING_PROVIDERS\b/);
    expect(readWebFile("components/modals/launch-result-modal.tsx")).not.toMatch(/\b(?:Codex|Claude)\s+Sign-in\b/);
  });
});
