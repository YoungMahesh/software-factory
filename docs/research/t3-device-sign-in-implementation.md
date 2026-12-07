# Device Sign-in implementation contract

Implements accepted [ADR 0163](../adr/0163-device-local-codex-sign-ins.md). T3 Connect is the only network transport. This contract coordinates the implementation; the ADR remains authoritative for product behavior.

## Before

```mermaid
flowchart TD
  Operator --> Dashboard[Factory Dashboard Providers]
  Dashboard --> Backend[Factory Backend]
  Backend --> Pool[Modal Sign-in Pool]
  Pool --> Sandbox[Development Sandbox]
  Device[Non-Modal T3 host] --> Missing[No Factory-managed device Sign-in]
```

## After

```mermaid
flowchart TD
  Operator --> Dashboard[Factory Dashboard Providers]
  Dashboard --> Backend[Factory Backend]
  Backend --> Pool[Modal Sign-in Pool]
  Pool --> Sandbox[Development Sandbox]
  Backend --> Connect[T3 Connect discovery and scoped bootstrap]
  Connect --> Approval{Host approval required?}
  Approval -->|Yes| Approve[Operator approves in existing T3 interface]
  Approval -->|No| Device[Non-Modal T3 host]
  Approve --> Device
  Device --> Login[Direct managed ChatGPT login]
  Login --> Credentials[Reusable provider credentials stay on device]
```

## Backend and Dashboard HTTP contract

All routes are under `/api/device-sign-ins`, authenticated by Dashboard Basic Auth; reject sandbox bearer credentials. All bodies reject unknown fields. Remote secrets, Connect tokens, proof keys, and raw exception text are never returned.

- `GET /`: `{devices: Device[]}`; reads locally retained state.
- `GET /hosts`: `{hosts: Host[]}`; explicitly discovers hosts in the saved T3 Connect account. Missing/expired account authorization gives an actionable error.
- `POST /`: `{environment_id: string}` → `Device` (201). Enroll the exact discovered target, generate its own proof key, and inspect it; do not start provider login automatically. Persist a waiting-for-approval record if required.
- `POST /{id}/refresh`: `{}` → `Device`. Retry enrollment/inspection, resume observing the same remote flow, and update online status. Never start a fresh login.
- `POST /{id}/login`: `{instance_id: string, replace?: boolean}` → `Device`. Existing working login requires `replace: true`. No active-work prohibition. Offline attempts fail without being queued.
- `POST /{id}/complete`: `{attempt_id: string, callback_url: string}` → `Device`. Bind callback to the current local attempt, remote flow, host, and instance; do not persist the callback URL.
- `POST /{id}/cancel`: `{attempt_id: string}` → `Device`. Cancel only that remote flow; preserve uncertain cancellation as pending/interrupted until reconciled.
- `POST /{id}/sign-out`: `{instance_id: string, confirmed: true}` → `Device`. Explicit target-side managed logout, never delete an instance or convert manual CLI configuration.
- `DELETE /{id}` → `Device`. Fence in-flight operations, erase the target's private key/session, stop reconciling it, and retain a public removed/revocation-unverified record with T3 revocation guidance. Do not deregister its Connect link or sign Codex out.

`Host = {environment_id: string, name: string}`. Display the stable ID alongside duplicate host names.

`Device = {id: string, environment_id: string, name: string, status: DeviceStatus, error: string|null, approval_code: string|null, access_url: string|null, instances: Instance[], attempt: Attempt|null, revocation_status: "unverified"|null, updated_at: string}`.

`DeviceStatus = "connecting"|"waiting_for_approval"|"ready"|"offline"|"reauth_required"|"unsupported"|"error"|"removed"`.

`Instance = {instance_id: string, name: string, managed: boolean, signed_in: boolean, account: string|null}`. Manual instances are visible as unsupported login targets, never silently rewritten. Use the remote server's reported managed capability; do not infer a working provider login from Connect access or from successful OAuth authorization alone.

`Attempt = {id: string, instance_id: string, phase: string, authorization_url: string|null, expires_at: string|null, error: string|null}`. Native phases are idle/starting/waiting/verifying/succeeded/failed/cancelled; the backend may additionally report expired/interrupted/cancelling. Retain the local attempt identity on page return and never expose a mismatched remote flow's authorization URL. The auth URL is only offered while an attempt needs interaction.

The Providers Codex tab adds a Device Sign-ins section independent of the Modal Profile selector/pool. Device UI owns its load/action state and refresh polling. Display host + selected instance/account, online/approval/interrupted states, auth link + callback input + cancel, explicit replacement/sign-out confirmations, and removed/revocation guidance. Existing sections remain functional when remote devices or Modal credentials are unavailable. No Tailscale controls or automatic agent linking.

## Remote transport interface

New deep module `sandbox.t3_device_client` owns the verified T3 wire protocol behind `DeviceClient`. Use Node built-in crypto/fetch/WebSocket (already on Factory Host) behind a Python wrapper; communicate through stdin/stdout, not secret command arguments. Package `.mjs` assets explicitly. No dependencies are needed merely for cryptography or WebSocket access.

```
DeviceClient.new_identity() -> dict                         # private JWK, opaque to service
DeviceClient.discover(access_token: str) -> list[Host]
DeviceClient.operate(access_token: str, environment_id: str,
    identity: dict, session: dict|None, operation: str,
    payload: dict|None = None) -> dict
```

Supported operations: `inspect`, `start`, `poll`, `complete`, `cancel`, `logout`. Payload uses native camelCase `instanceId`, `flowId`, `callbackUrl` (and optional native `methodId`). `inspect` returns `instances`; each other operation returns sanitized `auth`. Results may also contain `instances`. Every successful result includes private `session` material for backend persistence; the backend strips it from public views. An inspect may include the selected instance's auth state when `payload.instanceId` is supplied.

`RemoteError` exposes safe `code`, `message`, and optional `approval_code`. Codes: `approval_required`, `offline`, `unauthorized`, `unsupported`, `protocol`. It must never include raw upstream frames, token responses, URLs containing secrets, or provider credentials. The client pins target environment identity, account discovery and approved HTTPS Connect endpoints; it never accepts a user-supplied host URL. Explicit test seams may allow isolated local fixtures.

Relay bootstrap and environment token exchange use DPoP, required nonce challenges, scoped sessions (`providers:manage` plus `orchestration:read` for instance discovery), and target-identity checks. Refresh or rebootstrap only on classified authorization expiry, not after arbitrary write failures. Never blindly replay login start after an ambiguous transport failure. Unary/stream RPC frames must match pinned T3 Effect RPC framing and WebSocket ticket requirements; a stream snapshot must not consume an unbounded provider event stream.

## State and concurrency

Persist device records, per-target keys and sessions in FactoryStateStore singleton state, with the existing 0600 DB/WAL/SHM discipline. Retain the owning Connect account identity and block operations after account replacement/disconnect. Serialize Connect token rotation with the existing Connect worker rather than creating a competing refresh path. A remote call never holds a SQLite transaction open. Use per-target operation serialization and generation fencing so remove/cancel/new attempts cannot be overwritten by late results. Workers observe only enrolled targets/current attempts and never enqueue offline login starts.

Provider Registry declares which provider supports Device Sign-ins; add a `device_signin` boolean to its public manifest (true for Codex, false for others), keeping the dashboard manifest fixture/schema in agreement.

## Ownership and exit criteria

- Transport child owns `sandboxes/sandbox/t3_device_client/`, its protocol/crypto/packaging tests, and package-data declaration only. Exit: real implementation and passing focused tests, including a real local pinned T3 protocol check where possible; no fabricated live-success claim.
- Backend child owns `sandboxes/sandbox/device_signins/`, Connect account-token sharing, server/router wiring, Provider Registry/manifests/fixture, and service/route/restart/concurrency tests. Exit: durable scoped service exercised through injected transport and real SQLite/HTTP routes; no secret leakage or queued offline starts.
- Dashboard child owns Device Sign-in types, hook/components/tests and Providers integration. Exit: visible accepted workflow, targeted tests/typechecks, responsive UI, no coupling to Modal pool success. Consult local Next.js guides and subsystem instructions.
- Coordinator reviews all code, integrates commits, updates operator docs/readme/ADR implementation evidence, and runs the complete Python suite, documentation contracts/strict build, Dashboard tests/typechecks/build. Record live-verification limits. PR work uses the PR evidence policy; missing screenshots are explicitly disclosed when browser verification is unavailable.
