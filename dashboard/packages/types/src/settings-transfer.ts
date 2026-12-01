import { z } from "zod";

/** How an imported section differs from what this Factory has now. */
export const SettingsTransferStatusSchema = z.enum(["new", "changed", "unchanged"]);
export type SettingsTransferStatus = z.infer<typeof SettingsTransferStatusSchema>;

/** A setting inside a section; values are the file's and this Factory's, never a credential. */
export const SettingsTransferFieldSchema = z.object({
  key: z.string(),
  label: z.string(),
  current: z.unknown().nullable(),
  incoming: z.unknown().nullable(),
  change: z.enum(["new", "changed", "unchanged", "removed"]),
});
export type SettingsTransferField = z.infer<typeof SettingsTransferFieldSchema>;

export const SettingsTransferSectionSchema = z.object({
  id: z.string(),
  label: z.string(),
  status: SettingsTransferStatusSchema,
  fields: z.array(SettingsTransferFieldSchema),
  /** Fields that could not validate on this Factory, each with the reason. */
  skipped: z.array(z.object({ field: z.string(), reason: z.string() })),
  warnings: z.array(z.string()),
});
export type SettingsTransferSection = z.infer<typeof SettingsTransferSectionSchema>;

export const SettingsTransferPreviewSchema = z.object({
  schema_version: z.number(),
  sections: z.array(SettingsTransferSectionSchema),
  ignored_sections: z.array(z.string()),
});
export type SettingsTransferPreview = z.infer<typeof SettingsTransferPreviewSchema>;

export const SettingsTransferOutcomeSchema = z.enum(["applied", "unchanged", "failed"]);
export type SettingsTransferOutcome = z.infer<typeof SettingsTransferOutcomeSchema>;

export const SettingsTransferResultSchema = z.object({
  sections: z.array(SettingsTransferSectionSchema.extend({ outcome: SettingsTransferOutcomeSchema })),
});
export type SettingsTransferResult = z.infer<typeof SettingsTransferResultSchema>;
