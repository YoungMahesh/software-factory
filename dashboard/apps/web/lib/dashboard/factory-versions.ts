import type { HealthCheckResponse, VersionInfo } from "@dashboard/types";

export interface FactoryVersions {
  /** Factory Backend build identity. */
  version: VersionInfo | null;
  /** Factory Dashboard build identity. */
  dashboardCommit: string | null;
}

/**
 * Fetch the Factory Backend and Factory Dashboard build identities. The two requests are
 * independent: each reports through `apply` as soon as it lands, and a failure in one never
 * hides the other.
 */
export async function loadFactoryVersions(apply: (patch: Partial<FactoryVersions>) => void) {
  await Promise.all([
    fetch("/api/version", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data: VersionInfo | null) => apply({ version: data }))
      .catch((e) => console.error("Failed fetching version:", e)),
    fetch("/api/health", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data: HealthCheckResponse | null) => {
        if (data) apply({ dashboardCommit: data.dashboard_commit ?? null });
      })
      .catch((e) => console.error("Failed fetching health:", e)),
  ]);
}
