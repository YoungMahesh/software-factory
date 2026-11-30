import { useEffect, useState } from "react";
import { loadFactoryVersions, type FactoryVersions } from "@/lib/dashboard/factory-versions";

/** The Factory Backend and Factory Dashboard build identities shown in the shell header. */
export function useFactoryVersions(): FactoryVersions {
  const [versions, setVersions] = useState<FactoryVersions>({ version: null, dashboardCommit: null });
  useEffect(() => {
    let mounted = true;
    void loadFactoryVersions((patch) => {
      if (mounted) setVersions((current) => ({ ...current, ...patch }));
    });
    return () => {
      mounted = false;
    };
  }, []);
  return versions;
}
