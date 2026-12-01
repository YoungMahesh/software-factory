import { useMemo } from "react";
import { blockedReason, evaluateChecklist, type ChecklistEntry } from "@/lib/dashboard/setup-checklist";
import { useConnections, useHostConfig } from "./use-dashboard";

/** The Setup Checklist items still missing, from the modules whose state the rules read. */
export function useSetupChecklist(): ChecklistEntry[] {
  const hostConfig = useHostConfig();
  const modalProfiles = useConnections();
  const { settings, credentials, status } = hostConfig;
  const { profiles, defaultName, status: modalStatus } = modalProfiles;
  return useMemo(
    () =>
      evaluateChecklist({
        hostConfig: { settings, credentials, status },
        modalProfiles: { profiles, defaultName, status: modalStatus },
      }),
    [settings, credentials, status, profiles, defaultName, modalStatus],
  );
}

/** Why a feature is limited right now (an actionable message naming where to fix it), or null. */
export function useBlockedReason(featureId: string): string | null {
  const entries = useSetupChecklist();
  return blockedReason(entries, featureId);
}
