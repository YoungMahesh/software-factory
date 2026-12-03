"use client";
import { useEffect } from "react";
import { useBuilder, useModelFallback } from "@/hooks/use-dashboard";
import { EnrollmentControl } from "./enrollment-control";

export function BuilderFallbackControl({ sandboxId }: { sandboxId: string | null }) {
  const builder = useBuilder();
  const fallback = useModelFallback();
  const { loadPolicy, discover } = fallback;
  useEffect(() => { void loadPolicy(); }, [loadPolicy]);
  useEffect(() => {
    if (sandboxId) void discover(sandboxId);
  }, [sandboxId, discover]);
  return <div className="rounded-xl border border-hairline bg-canvas p-3 space-y-2">
    <EnrollmentControl value={builder.draft.fallback} onChange={fallback => builder.update({ fallback })}
      policy={fallback.policy} provider={builder.draft.provider} model={builder.draft.model}
      providers={fallback.discovery?.sandbox_id === sandboxId ? fallback.discovery.providers : []} />
    {!sandboxId && builder.draft.fallback.mode === "custom" && <p className="text-xs text-muted">Choose an existing sandbox to load custom model and sign-in choices.</p>}
    {fallback.error && <p role="alert" className="text-xs text-error">{fallback.error}</p>}
  </div>;
}
