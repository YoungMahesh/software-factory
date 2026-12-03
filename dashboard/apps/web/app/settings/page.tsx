import { Suspense } from "react";
import { SettingsView } from "@/components/settings/settings-view";

export default function SettingsPage() {
  return (
    <Suspense fallback={<p role="status" className="text-sm text-muted">Loading Factory Settings…</p>}>
      <SettingsView />
    </Suspense>
  );
}
