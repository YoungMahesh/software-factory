import type { ReactNode } from "react";

export const GENERAL_SECTION_ID = "settings-general";
export const CONNECTIONS_SECTION_ID = "settings-connections";
export const BACKUP_TRANSFER_SECTION_ID = "settings-backup-transfer";

/** Active section header and card container (ADR 0143). */
export function SettingsSection({
  id,
  title,
  groupLabel,
  description,
  children,
}: {
  id: string;
  title: string;
  groupLabel?: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="space-y-4 scroll-mt-4 min-w-0">
      <div className="space-y-1.5 border-b border-hairline pb-4">
        <div className="flex items-center justify-between gap-3">
          <h3 id={`${id}-title`} className="text-lg sm:text-xl font-bold tracking-tight text-ink">
            {title}
          </h3>
          {groupLabel && (
            <span className="inline-flex items-center rounded-full bg-primary/12 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wider text-primary-active shrink-0">
              {groupLabel}
            </span>
          )}
        </div>
        <p className="text-xs sm:text-sm text-muted">{description}</p>
      </div>
      {children}
    </section>
  );
}
