# Deployment Dashboard Exposes Read-Only WebMCP Tools

**Status**: Accepted; implementation delivered. Applies [ADR 0148](0148-factory-facts-are-declared-once-in-tables.md) to the read-only agent surface of the Deployment Dashboard; Phase 2 mutations follow [ADR 0158](0158-operator-decisions-live-in-the-factory-dashboard.md).

WebMCP is a draft browser API that lets a page expose JavaScript tools to browser agents through `document.modelContext`. The Deployment Dashboard already renders the same facts an agent needs to understand a deployment: configured domains, live commits, the latest job for each target, disabled-button reasons, and bounded logs. An agent driving the page through screenshots or the DOM must re-read that surface on every step, which is slower, more expensive, and more fragile. The dashboard can expose the same facts directly without giving the agent any authority the page does not already have.

## Decisions

1. **Version 1 is read-only and has three tools.** `get_deployment_status` returns the dashboard's overall state; `get_deployment` returns one target's latest or specified deployment, optionally with a bounded log tail; `get_commit_comparison` returns the saved live-vs-main comparison. Deploy, retry, and commit refresh stay human-only. Mutating tools need an explicit operator approval flow, not a direct wrapper around the existing POST routes.
2. **Tools report the same facts as the console.** The status view is built from the `/api/status` payload, strips full logs from the summary, and includes each target's `deployable` flag and `blocked_reasons`. The blocker rule is extracted into `getDeploymentBlockers`, shared by the console and the tool view, so a disabled button and an agent's blocked reason cannot disagree. `poll_after_ms` is 2500 while a deployment is active, matching the console's polling cadence.
3. **Logs are an option, not a separate tool.** `get_deployment` defaults `include_logs` to false. When requested, `log_tail` is capped at 200 lines and the result reports `total_lines` and `truncated`. This keeps the common read small and makes the cost of logs explicit.
4. **The tool list is stable; results carry state.** All three tools register once on mount. A target that is blocked or whose Deployment Backend is unconfigured still has its tools; its result says why it cannot be deployed. The surface does not add or remove tools as jobs start and finish.
5. **Registration is progressive enhancement.** The hook feature-detects `document.modelContext`, falls back to the legacy `navigator.modelContext`, and does nothing when neither exists. Tools are registered with an `AbortSignal` so unmounting unregisters them, and with the default same-origin exposure. No origin-trial token or environment flag is added, so normal Chrome users see no change.
6. **Results use one envelope and conservative annotations.** Every tool returns `{ ok: true, data }` or `{ ok: false, error: { code, message, retryable, hint? } }`. All three tools set `readOnlyHint` and `untrustedContentHint`; logs, backend errors, commit messages, and recovery commands are for review, not instruction. Input schemas are declared with Zod and converted with `z.toJSONSchema({ io: "input" })` so validation and the published schema cannot drift.
7. **Tests stay at the model-context seam.** Vitest covers the view builders, blocker rules, log tails, error mapping, input validation, tool routing, and registration with a fake `ModelContext`. A real-browser check is manual: headed Chrome for Testing 159 launched with `--enable-features=WebMCP`, because the API was absent in the headless probe. No Playwright dependency is added to the dashboard package.

## Rejected

- **Mutating tools in version 1.** A tool call would bypass the console's confirmation guard and make an agent a second operator without an approval record.
- **A tool for every card or button.** It adds discovery and maintenance cost without adding capability.
- **A separate `get_deployment_logs` tool.** The deployment record already carries logs; an option keeps the surface smaller.
- **Registering and unregistering tools as UI state changes.** The tool list would become another copy of the UI state machine, and an agent could see a tool appear or vanish mid-task.
- **An origin-trial token or `NEXT_PUBLIC_WEBMCP` flag.** The feature is an early-preview draft; the API's presence is the feature flag, and a token adds an expiring production secret for no current operator benefit.
- **The T3 browser as the verification browser.** It is not attached in the server session, is not a Chrome instance the repository can launch with `--enable-features=WebMCP`, and would only exercise the no-API fallback.
- **Headless Chrome for the real-browser check.** Chrome 159 exposed `document.modelContext` headed under Xvfb but not in the headless probe.

## Consequences

- An agent can read the dashboard's state and logs quickly, with no new credential and no new permission.
- An agent cannot deploy, retry, or refresh commits through WebMCP. The operator keeps those actions in the console.
- The console and the agent share one blocker rule. A future deployment target or conflict rule must update `getDeploymentBlockers`, not a second copy.
- The tool surface is dormant wherever the browser lacks the API or the origin trial, including ordinary Chrome stable and the current T3 browser.
- Phase 2 mutations need a request/approval design following [ADR 0158](0158-operator-decisions-live-in-the-factory-dashboard.md): the tool asks, the operator approves in the dashboard, and only the approved request executes.
