"use client";

import { useEffect, useState } from "react";
import type { ProviderManifestEntry } from "@dashboard/types";
import { fetchProviderManifest } from "@/lib/provider-manifest";

/** The Provider Registry, or null until it loads and whenever it cannot be read (the page then stays as it was). */
export function useProviderManifest(): ProviderManifestEntry[] | null {
  const [manifest, setManifest] = useState<ProviderManifestEntry[] | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    fetchProviderManifest(controller.signal).then(setManifest, () => setManifest(null));
    return () => controller.abort();
  }, []);
  return manifest;
}
