import type { HostConfigItem } from "@dashboard/types";
import type { ChecklistFacts, ChecklistRule } from "./index";

const action = { label: "Open General settings", href: "/settings#settings-host-defaults" };

/** The registered item for `key`, or undefined while Host Configuration has not loaded (so nothing is "missing"). */
function loaded(facts: ChecklistFacts, key: string): HostConfigItem | undefined {
  return facts.hostConfig.status === "ready" ? facts.hostConfig.settings.find((i) => i.key === key) : undefined;
}

const unset = (facts: ChecklistFacts, key: string) => {
  const item = loaded(facts, key);
  return !!item && !item.configured;
};

/** The Host Configuration settings of General (ADR 0130, decision 3): none has a maintainer default on a host. */
export const hostDefaultRules: readonly ChecklistRule[] = [
  {
    id: "git-identity",
    title: "Git name and email",
    blocks: [{ id: "git-commits", label: "Commit authorship in new sandboxes" }],
    message: "Save a git name and email in General so commits made in new sandboxes carry your identity.",
    action,
    missing: (facts) => unset(facts, "git_name") || unset(facts, "git_email"),
  },
  {
    id: "timezone",
    title: "Timezone",
    blocks: [{ id: "sandbox-timezone", label: "Sandbox clock and local times" }],
    message: "New sandboxes run in UTC until you save a timezone in General; it starts from your browser's.",
    action,
    missing: (facts) => unset(facts, "timezone"),
  },
  {
    id: "tunnel-domain",
    title: "Tunnel domain",
    blocks: [{ id: "desktop-links", label: "Desktop (XFCE) links" }],
    message:
      "Desktop links point at localhost until you save your Cloudflare tunnel domain in General. Skip this if you do not use a tunnel.",
    action,
    missing: (facts) => unset(facts, "tunnel_domain"),
  },
  {
    id: "ssh-public-key",
    title: "Sandbox SSH public key",
    blocks: [{ id: "sandbox-ssh", label: "SSH access to your sandboxes" }],
    message:
      "Sandboxes accept only the repository's built-in SSH key. Save your own public key in General to connect over SSH.",
    action,
    missing: (facts) => loaded(facts, "ssh_public_key")?.source === "default",
  },
];
