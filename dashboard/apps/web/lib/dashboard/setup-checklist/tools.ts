import type { ChecklistFeature, ChecklistFacts, ChecklistRule } from "./index";
import { providerTabHref } from "@/lib/provider-links";

const action = { label: "Open Providers", href: providerTabHref("codex") };

/** The provider CLIs the Local Factory runner reports, and what each blocks (ADR 0131, decision 4). */
const PROVIDER_TOOLS: ReadonlyArray<{ name: string; title: string; blocks: ChecklistFeature }> = [
  { name: "codex", title: "Install the Codex CLI", blocks: { id: "codex-cli", label: "Codex Sign-ins and Codex sandboxes" } },
  { name: "claude-code", title: "Install the Claude Code CLI", blocks: { id: "claude-code-cli", label: "Claude Code Sign-ins and Claude sandboxes" } },
  { name: "sops", title: "Install sops", blocks: { id: "central-config-store", label: "Encrypted environment files (Central Config Store) in new sandboxes" } },
  { name: "antigravity", title: "Install the Antigravity CLI", blocks: { id: "antigravity-cli", label: "Antigravity accounts and models" } },
  { name: "opencode", title: "Install the OpenCode CLI", blocks: { id: "opencode-cli", label: "OpenCode models" } },
];

/** A tool is missing when the runner could not find it, does not support it here, or (for sops) failed to fetch it. */
function absent(facts: ChecklistFacts, name: string) {
  const { available, status, tools } = facts.toolsReport;
  if (!available || status !== "ready") return undefined;
  const tool = tools.find((entry) => entry.name === name);
  if (!tool) return undefined;
  const gone = tool.status === "missing" || tool.status === "unsupported" || (name === "sops" && tool.status === "warn");
  return gone ? tool : undefined;
}

/**
 * Provider CLIs the Local Factory could not find at startup. Nothing is listed on a Factory Host (its image
 * ships them) or while the report has not loaded; the report is a snapshot, so restart `pnpm run dev` after installing.
 */
export const toolRules: readonly ChecklistRule[] = PROVIDER_TOOLS.map(({ name, title, blocks }) => ({
  id: `tool-${name}`,
  title,
  blocks: [blocks],
  message: (facts) => {
    const tool = absent(facts, name);
    return [tool?.detail, tool?.hint, "Restart `pnpm run dev` afterwards: the tool check runs at startup."].filter(Boolean).join(" ");
  },
  action,
  missing: (facts) => absent(facts, name) !== undefined,
}));
