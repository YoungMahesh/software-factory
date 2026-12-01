import { BACKUP_TRANSFER_SECTION_ID, SettingsSection } from "@/components/settings/section-nav";

/** Backup and Transfer: a placeholder until Settings Export and Credentials Transfer arrive (ADR 0132). */
export function BackupTransferSection() {
  return (
    <SettingsSection
      id={BACKUP_TRANSFER_SECTION_ID}
      title="Backup and Transfer"
      description="Move your configuration to another Factory Dashboard."
    >
      <div className="bg-surface-soft border border-hairline rounded-2xl p-4 sm:p-6 shadow-sm space-y-1 text-sm">
        <p className="font-semibold text-ink">Coming soon</p>
        <p className="text-xs sm:text-sm text-muted">
          A shareable Settings Export and a passphrase-encrypted Credentials Transfer will be available here. Neither
          exists yet.
        </p>
      </div>
    </SettingsSection>
  );
}
