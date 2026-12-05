import {
  isActiveDashboardDeploy,
  isActiveDocsDeploy,
  isActiveResourcesDeploy,
  type DashboardDeployRecord,
  type DeployerStatusPayload,
  type DocsDeployRecord,
  type ResourcesDeployRecord,
} from "./deploy-types";

export type DeploymentTarget = "dashboard" | "resources" | "docs";

export interface LatestDeployments {
  dashboard: DashboardDeployRecord | null;
  resources: ResourcesDeployRecord | null;
  docs: DocsDeployRecord | null;
}

export interface DeploymentBlockerOptions {
  /** The page is still loading its first status payload. */
  loading?: boolean;
  /** The operator has submitted this target and the request has not settled. */
  submitting?: Partial<Record<DeploymentTarget, boolean>>;
}

/**
 * The single source of truth for whether a deploy button is disabled, shared by
 * the console and the read-only WebMCP status view. The rules mirror the
 * Deployment Backend's own conflict rules: Factory Dashboard and Resources
 * Dashboard share the VPS build slot, while Factory Docs is independent.
 */
export function getDeploymentBlockers(
  target: DeploymentTarget,
  status: DeployerStatusPayload | null,
  latest: LatestDeployments,
  options: DeploymentBlockerOptions = {},
): string[] {
  const blockers: string[] = [];

  if (options.loading) {
    blockers.push("Deployment status is still loading.");
  }
  if (status?.deployment_backend_configured === false) {
    blockers.push("Deployment Backend is not configured.");
  }

  if (target === "docs") {
    if (latest.docs?.recovery_required) {
      blockers.push("Factory Docs deployment requires recovery.");
    }
    if (options.submitting?.docs || isActiveDocsDeploy(latest.docs)) {
      blockers.push("A Factory Docs deployment is already running.");
    }
    return blockers;
  }

  if (latest.dashboard?.recovery_required) {
    blockers.push("Factory Dashboard deployment requires recovery.");
  }
  if (latest.resources?.recovery_required) {
    blockers.push("Resources Dashboard deployment requires recovery.");
  }
  if (options.submitting?.dashboard || isActiveDashboardDeploy(latest.dashboard)) {
    blockers.push("A Factory Dashboard deployment is already running.");
  }
  if (options.submitting?.resources || isActiveResourcesDeploy(latest.resources)) {
    blockers.push("A Resources Dashboard deployment is already running.");
  }

  return blockers;
}
