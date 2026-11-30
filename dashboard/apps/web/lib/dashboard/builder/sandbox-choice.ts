import type { FactoryAppView, SandboxSummary } from "@dashboard/types";
import type { launchRequestBody } from "./launch-request";

/**
 * Which Development Sandbox hosts the next Builder Workspace (ADR 0121). `auto` follows the
 * default (the sandbox last used, else a new one) until the operator picks.
 */
export type SandboxChoice = { mode: "auto" } | { mode: "new" } | { mode: "existing"; sandboxId: string };

/** What the Builder has selected that a sandbox must provide. Mirrors the backend's FeatureRequirements. */
export interface FeatureRequirements {
  profile: string | null;
  testing: boolean;
  vm: boolean;
  react_native: boolean;
  browser: boolean;
  xfce: boolean;
  modal: boolean;
  sops: boolean;
  t3_persist: boolean;
}

/** Features match as "at least these"; these are the ones that can be required. */
const FEATURE_FLAGS = ["vm", "react_native", "browser", "xfce", "modal", "sops", "t3_persist"] as const;

/**
 * The requirements of a launch request. Settings such as memory and ports are not requirements,
 * and the Modal Profile and testing mode must match exactly.
 */
export function requirementsFor(body: ReturnType<typeof launchRequestBody>): FeatureRequirements {
  return {
    profile: body.profile ?? null,
    testing: body.testing,
    vm: Boolean(body.vm || body.xfce),
    react_native: body.react_native,
    browser: body.browser,
    xfce: body.xfce,
    modal: body.modal,
    sops: body.sops,
    t3_persist: !body.no_t3_persist,
  };
}

/** Whether a sandbox can host a workspace with these requirements: recorded, with T3, and still alive or booting. */
export function isEligible(sandbox: SandboxSummary, required: FeatureRequirements): boolean {
  const features = sandbox.features;
  if (!features || !features.t3) return false;
  if (!(sandbox.running || sandbox.booting)) return false;
  if ((features.profile ?? null) !== required.profile || Boolean(features.testing) !== required.testing) return false;
  return FEATURE_FLAGS.every((flag) => features[flag] || !required[flag]);
}

export function eligibleSandboxes(sandboxes: SandboxSummary[], required: FeatureRequirements): SandboxSummary[] {
  return sandboxes.filter((sandbox) => isEligible(sandbox, required));
}

/** The sandbox of the newest Builder Workspace that has one. */
export function lastUsedSandboxId(apps: FactoryAppView[]): string | null {
  const newest = [...apps]
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .find((app) => app.requested_sandbox_id || app.sandbox_id);
  return newest ? (newest.requested_sandbox_id ?? newest.sandbox_id ?? null) : null;
}

/** The sandbox id to launch on, or null to launch a new sandbox. A choice no longer offered falls back to the default. */
export function resolveChoice(
  choice: SandboxChoice,
  eligible: SandboxSummary[],
  apps: FactoryAppView[],
): string | null {
  if (choice.mode === "new") return null;
  const offered = (id: string | null) => (id && eligible.some((sandbox) => sandbox.id === id) ? id : null);
  if (choice.mode === "existing") {
    const chosen = offered(choice.sandboxId);
    if (chosen) return chosen;
  }
  return offered(lastUsedSandboxId(apps));
}
