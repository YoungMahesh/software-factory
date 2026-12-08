import Link from "next/link";

/** The Providers tab points at the one place these credentials are edited (ADR 0126 amendment). */
export function OpenCodeProviderPanel() {
  return (
    <section className="space-y-3 rounded-xl border border-hairline bg-surface-soft p-4 sm:p-5">
      <h2 className="text-xl font-semibold">OpenCode</h2>
      <p className="text-sm text-muted">
        OpenCode Go, Exa web search, and Context7 credentials are managed in Factory Settings → Connections → OpenCode.
        Every new sandbox and every snapshot restore receives the current values.
      </p>
      <Link
        className="inline-flex items-center justify-center rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-on-primary transition-colors hover:bg-primary-active"
        href="/settings?section=connections#settings-opencode"
      >
        Manage OpenCode credentials
      </Link>
    </section>
  );
}
