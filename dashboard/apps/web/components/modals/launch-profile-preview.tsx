import { type ProfilePreviewView, profilePreviewScope } from "@/lib/launch-profile-preview";

export function LaunchProfilePreview({ view, profile, testing, onRefresh, disabled }: {
  view: ProfilePreviewView;
  profile: string;
  testing: boolean;
  onRefresh: () => void;
  disabled: boolean;
}) {
  const current = view.scope === profilePreviewScope(profile, testing);
  const loading = !current || view.loading;
  return <section aria-label="Claude and Codex profiles" className="rounded-xl border border-hairline bg-surface-soft p-3 space-y-2 text-xs">
    <div className="flex items-center justify-between gap-2">
      <h4 className="font-medium text-ink">Profiles for this sandbox</h4>
      <button type="button" className="text-primary underline disabled:opacity-50" disabled={disabled || loading} onClick={onRefresh}>Refresh profiles</button>
    </div>
    <div aria-live="polite">
      {loading ? <p className="text-muted">Checking Claude and Codex profiles…</p>
        : view.error ? <p role="alert" className="text-error">{view.error} Refresh profiles before launching.</p>
          : view.preview && <dl className="space-y-2">
            {(["claude", "codex"] as const).map((provider) => {
              const selected = view.preview![provider];
              return <div key={provider}>
                <dt className="font-medium text-ink">{provider === "claude" ? "Claude" : "Codex"}{selected.label ? ` · Profile ${selected.label}` : ""}</dt>
                <dd className="text-muted">{selected.saved_login
                  ? `Saved sign-in · ${selected.account || "Account details unavailable"}`
                  : selected.label ? "Manual sign-in required"
                    : selected.configured ? "No available profile · manual sign-in required" : "No profile pool configured · manual sign-in required"}</dd>
              </div>;
            })}
          </dl>}
    </div>
    <p className="text-muted">Profiles are checked again at launch. Changes require another review.</p>
  </section>;
}
