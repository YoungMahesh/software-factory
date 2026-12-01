import { SandboxSignInsPreviewSchema, type SandboxSignInsPreview } from "@dashboard/types";
import { extractApiError } from "@/lib/format";

export interface SignInPreviewView {
  scope: string;
  loading: boolean;
  preview: SandboxSignInsPreview | null;
  error: string;
}

export const emptySignInPreview: SignInPreviewView = { scope: "", loading: false, preview: null, error: "" };
export const signInPreviewScope = (modalProfile: string) => JSON.stringify([modalProfile]);

export function reviewedSignInPreview(view: SignInPreviewView, modalProfile: string) {
  return view.scope === signInPreviewScope(modalProfile) && !view.loading && !view.error ? view.preview : null;
}

/** Owns cancellation and late responses for the form's availability reads. A read never launches. */
export function createSignInPreviewObserver(
  request: typeof fetch,
  publish: (view: SignInPreviewView) => void,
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
    async load(modalProfile: string, enabled: boolean) {
      cancel();
      const current = generation;
      const scope = signInPreviewScope(modalProfile);
      if (!enabled) {
        publish({ ...emptySignInPreview, scope });
        return;
      }
      controller = new AbortController();
      publish({ scope, loading: true, preview: null, error: "" });
      try {
        const query = modalProfile ? `?${new URLSearchParams({ profile: modalProfile })}` : "";
        const response = await request(`/api/sandboxes/launch-profiles${query}`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error((await extractApiError(response)).message);
        const parsed = SandboxSignInsPreviewSchema.safeParse(await response.json());
        if (!parsed.success) throw new Error("Could not verify the sign-in preview.");
        if (current === generation) publish({ scope, loading: false, preview: parsed.data, error: "" });
      } catch (error) {
        if (current === generation) publish({ scope, loading: false, preview: null,
          error: error instanceof Error ? error.message : "Could not load sign-ins." });
      }
    },
  };
}
