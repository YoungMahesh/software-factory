import { ProviderManifestSchema, type ProviderManifestEntry } from "@dashboard/types";
import { extractApiError } from "@/lib/format";

/** The Provider Registry as the Factory Backend serves it (`GET /api/providers`, ADR 0149). */
export async function fetchProviderManifest(signal?: AbortSignal): Promise<ProviderManifestEntry[]> {
  const response = await fetch("/api/providers", { cache: "no-store", signal });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return ProviderManifestSchema.parse(await response.json());
}
