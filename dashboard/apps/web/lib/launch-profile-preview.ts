import { SandboxProfilesPreviewSchema, type SandboxProfilesPreview } from "@dashboard/types";
import { extractApiError } from "@/lib/format";

export interface ProfilePreviewView {
  scope: string;
  loading: boolean;
  preview: SandboxProfilesPreview | null;
  error: string;
}

export const emptyProfilePreview: ProfilePreviewView = { scope: "", loading: false, preview: null, error: "" };
export const profilePreviewScope = (profile: string) => JSON.stringify([profile]);

export function reviewedProfilePreview(view: ProfilePreviewView, profile: string) {
  return view.scope === profilePreviewScope(profile) && !view.loading && !view.error ? view.preview : null;
}

/** Owns cancellation and late responses for the form's availability reads. A read never launches. */
export function createProfilePreviewObserver(
  request: typeof fetch,
  publish: (view: ProfilePreviewView) => void,
) {
  let generation = 0;
  let controller: AbortController | null = null;

  function cancel() {
    generation++;
    controller?.abort();
    controller = null;
  }

  return {
    cancel,
    async load(profile: string, enabled: boolean) {
      cancel();
      const current = generation;
      const scope = profilePreviewScope(profile);
      if (!enabled) {
        publish({ ...emptyProfilePreview, scope });
        return;
      }
      controller = new AbortController();
      publish({ scope, loading: true, preview: null, error: "" });
      try {
        const query = profile ? `?${new URLSearchParams({ profile })}` : "";
        const response = await request(`/api/sandboxes/launch-profiles${query}`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error((await extractApiError(response)).message);
        const parsed = SandboxProfilesPreviewSchema.safeParse(await response.json());
        if (!parsed.success) throw new Error("Could not verify the profile preview.");
        if (current === generation) publish({ scope, loading: false, preview: parsed.data, error: "" });
      } catch (error) {
        if (current === generation) publish({ scope, loading: false, preview: null,
          error: error instanceof Error ? error.message : "Could not load profiles." });
      }
    },
  };
}
