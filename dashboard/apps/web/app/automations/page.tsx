"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import AutomationInboxPage from "@/components/automation-inbox-page";

function AutomationsRouteInner() {
  const searchParams = useSearchParams();
  return (
    <AutomationInboxPage initialRepo={searchParams.get("repo") ?? ""} />
  );
}

export default function AutomationsRoute() {
  return (
    <Suspense
      fallback={
        <p role="status" className="p-6 text-sm text-muted">
          Loading Automations…
        </p>
      }
    >
      <AutomationsRouteInner />
    </Suspense>
  );
}
