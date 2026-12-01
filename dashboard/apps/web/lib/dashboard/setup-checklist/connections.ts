import { githubAccess } from "../connections";
import type { ChecklistFacts, ChecklistRule } from "./index";

const action = { label: "Open Connections", href: "/settings#settings-connections" };

/**
 * The Connections that features depend on (ADR 0130, decisions 13 and 14). While a module has not
 * loaded its rule reports nothing, so a slow backend never shows a false "missing".
 */
export const connectionRules: readonly ChecklistRule[] = [
  {
    id: "modal-profile",
    title: "Add a Modal Profile",
    blocks: [{ id: "launch-sandbox", label: "Launching sandboxes" }],
    message: "Add a Modal Profile in Connections before launching sandboxes: Modal runs them, and none is saved yet.",
    action,
    missing: (facts: ChecklistFacts) => facts.modalProfiles.status === "ready" && facts.modalProfiles.profiles.length === 0,
  },
  {
    id: "github",
    title: "Connect GitHub",
    blocks: [
      { id: "repository-catalog", label: "The Repository Catalog and repository pickers" },
      { id: "scratchpad-issues", label: "Scratchpad and Issues" },
    ],
    message:
      "Add a GitHub token and your GitHub organization under GitHub access in Connections to list repositories and use the Scratchpad and Issues.",
    action,
    missing: (facts) => githubAccess(facts.hostConfig).connected === false,
  },
];
