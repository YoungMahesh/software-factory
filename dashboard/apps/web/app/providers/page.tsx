import { redirect } from "next/navigation";
import { providersSettingsHref } from "@/lib/provider-links";

/** The top-level Providers page moved into Factory Settings; keep old bookmarks working. */
export default async function ProvidersRoute({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  const params = await searchParams;
  const provider = Array.isArray(params.provider) ? params.provider[0] : params.provider;
  redirect(providersSettingsHref(provider));
}
