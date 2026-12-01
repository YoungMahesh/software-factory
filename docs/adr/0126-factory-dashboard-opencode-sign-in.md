# Factory Dashboard OpenCode Sign-in

**Status**: Accepted and implemented in this branch. Extends [ADR 0020](0020-opencode-go-provider-and-target-project-prerequisite.md), follows the host-held precedent of [ADR 0120](0120-factory-dashboard-antigravity-login.md), and adds an OpenCode tab to the Providers section of [ADR 0125](0125-merge-provider-sign-ins-into-providers.md). The bodies of those ADRs are unchanged.

The Factory Dashboard will manage one host-wide **OpenCode Sign-in**: a single OpenCode Go API key, stored privately on the Factory Host, that the OpenCode Provider uses. The operator pastes the key into the Providers page. Factory verifies it through OpenCode's usage endpoint without sending a model request, and saves it only after verification succeeds. Fresh Dashboard, Builder, and CLI `--remote` T3 launches read the key from this store. The environment variable `OPENCODE_GO_API_KEY` is imported once as a seed; after that, the host store is authoritative.

## Decisions

- **One host-wide Sign-in.** The Factory Host holds at most one OpenCode Sign-in. It has no Modal Profile selector, no A/B/C slots, and no Sandbox Claims. A static API key can serve concurrent Development Sandboxes without exclusive claims.
- **Verify without model spend.** Saving or re-checking calls OpenCode's documented usage endpoint with the key as a Bearer token. A successful response confirms the key. A rejected key and a key without an active OpenCode Go subscription are reported as distinct sign-in failures. Network failures, timeouts, and server errors are reported as temporarily unavailable and never mark a saved key bad. A save replaces the previous key only after verification succeeds, so a failed save leaves the stored Sign-in unchanged.
- **One-time import.** The first time the host store is read with no OpenCode record, a non-empty `OPENCODE_GO_API_KEY` is imported as an unchecked Sign-in, without any network call. From then on the host store is authoritative: removing the Sign-in is not undone by a restart while the environment variable is still set.
- **Host launches read the store.** On the Factory Host, fresh Dashboard, Builder, and CLI `--remote` T3 launches (not snapshot restores) receive the key from the store in place of dotenv or process environment values. When the store is empty, the key is removed from the launch, a one-line warning records that OpenCode sign-in is required, and creation continues. The T3 `opencode` provider instance gate, the Builder model choice gate, and the Writing Model's OpenCode gate read the same store. Ordinary local CLI launches keep using the environment variable.
- **Existing sandboxes and snapshots are unchanged.** Running sandboxes and snapshot restores keep the key they already have.
- **The key is never returned.** No API response or log contains the key. Responses show only a masked hint made of the last four characters.

## Context

OpenCode Go authenticates with a static API key from the OpenCode console. It has no OAuth or device-code flow, so the browser login used for Codex, Claude, and Antigravity does not apply. Today one factory-wide environment variable is copied into every T3 sandbox and gates the T3 provider instance, the Builder model choice, and the Writing Model option. The dashboard cannot show whether that key is present or valid, and changing it requires changing the environment. The public documentation disagrees about where OpenCode itself stores keys, so this decision keeps injecting the key through the environment instead of writing OpenCode's own credential store.

## Considered Options

- **A named list of keys, like Antigravity.** Rejected. The runtime uses one process-wide key and one T3 OpenCode instance. Per-instance key isolation in T3 is not established, so several named keys would look selectable without changing what actually runs.
- **An A/B/C pool with Sandbox Claims.** Rejected. A static key has no refresh rotation, so exclusive claims would protect nothing.
- **Keep the environment variable only.** Rejected. The dashboard would have no way to show or change the key.

## Consequences

- The OpenCode Sign-in is a saved API key rather than a browser login, so it has no Login Attempt and no pending state.
- After the one-time import, changing `OPENCODE_GO_API_KEY` on the Factory Host does not affect fresh hosted launches. The dashboard is the place to change the key.
- Local CLI launches still read the environment variable, so the host and local sources can differ by design.
- Removing the Sign-in forgets the key locally. It does not revoke the key at OpenCode.
- `factory.db` now holds an OpenCode credential and needs the same backup care as other host-held credentials.

## Unverified

We have no live OpenCode Go subscription, so verification is synthetic only. The following are not established:

- The exact response bodies of OpenCode's 401 and 403 answers from the usage endpoint. The status codes are relied on; the body text is not.
- Whether service-account keys behave the same way on the usage endpoint.
- That key import and verification against the real service have been exercised.

Quota observation and pings are described in a later amendment of this ADR.
