"use client";

import Link from "next/link";
import { useBlockedReason } from "@/hooks/use-setup-checklist";

/**
 * Says why a feature is unavailable and links to where it is fixed (ADR 0130, decision 13).
 * Renders nothing while the feature works, or while the facts it depends on are still loading.
 */
export function BlockedNotice({ featureId, className = "" }: { featureId: string; className?: string }) {
  const reason = useBlockedReason(featureId);
  if (!reason) return null;
  return (
    <p role="status" data-blocked-feature={featureId} className={`text-xs text-error break-words ${className}`}>
      {reason}{" "}
      <Link href="/settings#settings-connections" className="text-primary hover:underline whitespace-nowrap">
        Open Connections
      </Link>
    </p>
  );
}
