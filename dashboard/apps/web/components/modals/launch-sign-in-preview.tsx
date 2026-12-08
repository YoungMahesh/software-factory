import { type SignInPreviewView, signInPreviewScope } from "@/lib/launch-sign-in-preview";
import { providerLabel } from "@/lib/provider-ui";

export function LaunchSignInPreview({ view, profile, onRefresh, disabled }: {
  view: SignInPreviewView;
  /** The Modal Profile the launch targets. */
  profile: string;
  onRefresh: () => void;
  disabled: boolean;
}) {
  const current = view.scope === signInPreviewScope(profile);
  const loading = !current || view.loading;
  return <section aria-label="Claude and Codex sign-ins" className="rounded-xl border border-hairline bg-surface-soft p-3 space-y-2 text-xs">
    <div className="flex items-center justify-between gap-2">
      <h4 className="font-medium text-ink">Sign-ins for this sandbox</h4>
      <button type="button" className="text-primary underline disabled:opacity-50" disabled={disabled || loading} onClick={onRefresh}>Refresh sign-ins</button>
    </div>
    <div aria-live="polite">
      {loading ? <p className="text-muted">Checking Claude and Codex sign-ins…</p>
        : view.error ? <p role="alert" className="text-error">{view.error} Refresh sign-ins before launching.</p>
          : view.preview && <dl className="space-y-2">
            {(["claude", "codex"] as const).map((provider) => {
              const selected = view.preview![provider];
              return <div key={provider}>
                <dt className="font-medium text-ink">{providerLabel(provider)}{selected.label ? ` · Sign-in ${selected.label}` : ""}</dt>
                <dd className="text-muted">{selected.saved_login
                  ? `Saved sign-in · ${selected.account || "Account details unavailable"}`
                  : selected.label ? "Manual sign-in required"
                    : selected.configured ? "No available sign-in · manual sign-in required" : "No Sign-in Pool configured · manual sign-in required"}</dd>
              </div>;
            })}
          </dl>}
    </div>
    <p className="text-muted">Sign-ins are checked again at launch. Changes require another review.</p>
  </section>;
}
