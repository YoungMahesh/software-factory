import { z } from "zod";

/** The Sign-in Pool facts of a Provider that has one, as served by `GET /api/providers`. */
export const ProviderPoolManifestSchema = z.object({
  labels: z.array(z.string()),
  sandbox_labels: z.array(z.string()),
  refresher_label: z.string(),
  prefix_setting_key: z.string(),
});

/** One Provider of the Provider Registry, as served by `GET /api/providers` (ADR 0149). Structural facts only. */
export const ProviderManifestEntrySchema = z.object({
  id: z.string(),
  title: z.string(),
  pool: ProviderPoolManifestSchema.nullable(),
  quota: z.boolean(),
  automation: z.boolean(),
  /** Optional while older Factory Backends and checked-in fixtures are still supported. */
  device_signin: z.boolean().optional(),
});

export const ProviderManifestSchema = z.array(ProviderManifestEntrySchema);

export type ProviderPoolManifest = z.infer<typeof ProviderPoolManifestSchema>;
export type ProviderManifestEntry = z.infer<typeof ProviderManifestEntrySchema>;
