"use client";

import { useEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { FeedbackViewport } from "@/components/feedback-viewport";
import { DashboardContext } from "@/hooks/use-dashboard";
import { createDashboard, windowBrowser, type Dashboard } from "@/lib/dashboard";

/**
 * The one React adapter for the dashboard modules: creates them, keeps the Route in step with
 * the router, starts and stops them with the page, and renders the shared viewports.
 */
export function DashboardHost({
  children,
  dashboard: provided,
}: {
  children: ReactNode;
  /** A prebuilt dashboard, for tests. */
  dashboard?: Dashboard;
}) {
  const pathname = usePathname();
  const [dashboard] = useState(
    () => provided ?? createDashboard({ path: pathname, browser: windowBrowser }),
  );

  useEffect(() => {
    dashboard.route.set(pathname);
  }, [dashboard, pathname]);

  useEffect(() => dashboard.start(), [dashboard]);

  return (
    <DashboardContext.Provider value={dashboard}>
      {children}
      <FeedbackViewport />
    </DashboardContext.Provider>
  );
}
