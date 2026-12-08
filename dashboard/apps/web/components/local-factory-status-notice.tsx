/**
 * Shown in Settings → Providers in a Local Factory (ADR 0131, decision 6): sandboxes read pool status through a signed HTTPS
 * request to the Factory Backend, and no status token is minted for a localhost endpoint.
 */
export function LocalFactoryStatusNotice() {
  return (
    <p
      id="local-factory-status-notice"
      role="note"
      className="rounded-lg border border-hairline bg-canvas px-3 py-2 text-xs sm:text-sm text-muted"
    >
      This is a Local Factory. Inside a sandbox, <code>codexprofile status</code> and <code>claudeprofile status</code>{" "}
      need a public HTTPS endpoint for the Factory Backend, so they report that pool status is unavailable. Sign-in
      allocation and everything else here work against localhost.
    </p>
  );
}
