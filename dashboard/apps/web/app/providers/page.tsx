import { Suspense } from "react";
import { ProvidersPage } from "@/components/providers-page";

export default function ProvidersRoute() {
  return (
    <Suspense fallback={<p role="status" className="text-muted">Loading Providers…</p>}>
      <ProvidersPage />
    </Suspense>
  );
}
