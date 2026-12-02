import { QUOTA_REFRESHER_SECTION_ID } from "@/components/settings/quota-refresher-section";

export const GENERAL_SECTION_ID = "settings-general";
export const CONNECTIONS_SECTION_ID = "settings-connections";
export const BACKUP_TRANSFER_SECTION_ID = "settings-backup-transfer";

const SECTIONS = [
  { id: GENERAL_SECTION_ID, label: "General" },
  { id: CONNECTIONS_SECTION_ID, label: "Connections" },
  { id: "settings-model-fallback", label: "Model Fallback" },
  { id: QUOTA_REFRESHER_SECTION_ID, label: "Quota Refresher" },
  { id: BACKUP_TRANSFER_SECTION_ID, label: "Backup and Transfer" },
] as const;

/** In-page links to the Factory Settings sections (ADR 0130, decision 14). */
export function SettingsSectionNav() {
  return (
    <nav aria-label="Factory Settings sections" className="flex flex-wrap gap-2">
      {SECTIONS.map(({ id, label }) => (
        <a
          key={id}
          href={`#${id}`}
          className="px-3 py-1.5 rounded-full border border-hairline bg-surface-card text-xs sm:text-sm font-medium text-ink hover:bg-canvas"
        >
          {label}
        </a>
      ))}
    </nav>
  );
}

/** A section's heading and introduction; its cards follow as children. */
export function SettingsSection({
  id,
  title,
  description,
  children,
}: {
  id: string;
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="space-y-4 scroll-mt-4">
      <div className="space-y-1">
        <h3 id={`${id}-title`} className="text-lg sm:text-xl font-bold tracking-tight text-ink">
          {title}
        </h3>
        <p className="text-xs sm:text-sm text-muted">{description}</p>
      </div>
      {children}
    </section>
  );
}
