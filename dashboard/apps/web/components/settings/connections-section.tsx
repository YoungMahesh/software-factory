import Link from "next/link";
import { CONNECTIONS_SECTION_ID, SettingsSection } from "@/components/settings/section-nav";

/**
 * Connections: saved credentials for external services (ADR 0130, decision 14). Empty until the
 * Modal Profile and GitHub slice adds the first one. Provider Sign-ins stay on Providers.
 */
export function ConnectionsSection() {
  return (
    <SettingsSection
      id={CONNECTIONS_SECTION_ID}
      title="Connections"
      description="Credentials the factory uses for external services, such as Modal Profiles and GitHub access. They are never shown again after saving."
    >
      <div className="bg-surface-soft border border-hairline rounded-2xl p-4 sm:p-6 shadow-sm space-y-1 text-sm">
        <p className="font-semibold text-ink">No Connections yet</p>
        <p className="text-xs sm:text-sm text-muted">
          Nothing can be connected here yet. Provider Sign-ins (Codex, Claude, Antigravity, OpenCode) are managed on{" "}
          <Link href="/providers" className="text-primary hover:underline">
            Providers
          </Link>
          .
        </p>
      </div>
    </SettingsSection>
  );
}
