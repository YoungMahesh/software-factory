# T3 Connect device Codex Sign-in research

**Scope:** Can the Factory Dashboard select a non-Modal T3 Connect device and establish a separate Codex Sign-in there, potentially reusing one ChatGPT account across devices? Pinned T3 Code release: **v0.1.11**, from `sandboxes/shared/image/manifest.yaml`; tag commit [`59651c1761f6c63e9b6056839067066968e6a406`](https://github.com/pingdotgg/t3code/tree/59651c1761f6c63e9b6056839067066968e6a406). This note attributes no behavior from upstream `main` to the pinned version.

## Finding

**Follow-up:** the [connection trace](t3-device-management-connection.md) now identifies a source-supported Factory integration sequence, and the [authentication trace](t3-codex-device-auth-flows.md) verifies managed credential storage on the selected host. The earlier gaps below describe this initial exploration; they are not a claim that upstream lacks the integration. Factory implementation and live verification remain outstanding.

**T3 already offers remote Codex sign-in in its own interface.** Its Codex guide instructs the user to select the remote environment before connecting ChatGPT in Settings → Providers. The product capability exists; the unresolved question is how Factory Dashboard should integrate it. [Pinned Codex guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/providers-codex.md#connect-with-chatgpt)

**No complete Factory management transport is verified enough to recommend yet.** T3 Connect provides authenticated host/environment discovery and a way for a client device to connect to an environment. This research did not verify the complete route by which Factory Backend would authenticate to a selected non-Modal environment and invoke provider authentication using an appropriately scoped credential. This is an evidence gap, not proof that T3 lacks such a route.

The relay API's `GET /v1/environments` lists environments linked to the T3 Connect account. Its client API supports linking/unlinking environments, tunnel lifecycle and T3 Chat linking. It is not a device shell or provider-management API. Separate registered-device endpoints concern mobile push registration, not arbitrary host administration. [Pinned relay contracts](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/packages/contracts/src/relay.ts#L1080-L1168)

The documented workflow is for the user to sign into the same T3 Connect account on another device and choose an environment. For headless/CLI hosts, the host owner runs `t3 up`/`t3 connect`; that starts the T3 service and completes Connect sign-in. This documents discovery and interactive host setup, not remote arbitrary command execution. [Pinned remote-access guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/remote-access.md#t3-connect)

## Provider authentication surface

The pinned server RPC defines `provider.auth.start`, `provider.auth.cancel`, `provider.auth.subscribe` and related operations. Start/cancel take a `ProviderInstanceId`; auth state includes instance ID, phase, flow ID, authorization URL, expiry and interaction. These operations are dispatched by the environment's authenticated WebSocket server, and start/cancel require `AuthProvidersManageScope`. This is an environment server management interface, not a T3 Connect relay endpoint. [Pinned RPC contracts](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/packages/contracts/src/rpc.ts#L753-L810), [provider setup schemas](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/packages/contracts/src/providerSetup.ts#L94-L150), [authorization map](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/apps/server/src/auth/RpcAuthorization.ts#L70-L85), [WebSocket dispatch](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/apps/server/src/ws.ts#L2650-L2680).

The provider instance is the operation target, so the protocol's granularity is one configured instance in one T3 environment. T3's Codex guide distinguishes its managed ChatGPT connection from an existing Codex CLI login and describes multiple accounts as separate Codex instances. CLI auth uses `CODEX_HOME` on the environment machine; a separate home owns separate login state. This supports separate CLI logins per host home, but does not prove remote persistence details for every managed provider flow or isolation of credential stores between instances under one OS user. [Pinned Codex guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/providers-codex.md#use-an-existing-codex-login), [multiple accounts](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/providers-codex.md#use-multiple-accounts).

## Identity, access and lifecycle limits

- Relay discovery is account-scoped: it lists environments linked to the authenticated T3 Connect account. It does not establish Factory ownership, sandbox identity, durable hardware identity, or that an environment remains online when selected. A selected environment must be reachable before its server RPC can work. [Pinned relay contracts](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/packages/contracts/src/relay.ts#L1080-L1168), [remote access guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/remote-access.md#t3-connect).
- Connect machine capacity is account-wide (free 3; paid T3 Chat tiers higher); capacity is not a management transport guarantee. [Pinned guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/remote-access.md#more-machines-with-t3-chat).
- Provider auth requires a manage scope. T3's security documentation says a full-scope client, including a T3 Connect device, can do everything the environment server's OS user can do. The source does not establish a provider-auth-only credential or Factory-owned pairing model for arbitrary devices. [Pinned security policy](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/SECURITY.md).
- T3 Connect device approval controls client devices accessing a host. It is not Factory Dashboard authorization to administer host provider settings. [Pinned remote access guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/remote-access.md#approve-new-devices).

## Feasibility gates and operator decisions

Before recommending an implementation transport, upstream or Factory must establish:

1. A supported API to enumerate connected **host environments** with a durable, user-visible identity, online/reachability status, and a way to distinguish duplicate or stale names. Relay environment IDs are opaque account records; the pinned sources do not guarantee durable device identity or an offline marker sufficient for selection.
2. A supported way for Factory to open an authenticated management channel to a selected non-Modal environment, including reconnect behavior and explicit target binding that cannot silently drift.
3. Safe authorization. Provider auth requires `providers:manage`-equivalent scope. T3 documents scoped pairing and session issuance and separately grantable provider management; verify the exact minimum scopes and Factory's enrollment/revocation path. [Pinned access management guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/remote-access.md#manage-or-revoke-access)
4. The intended Sign-in: T3's managed “Connect with ChatGPT” credential or Codex CLI `auth.json`. Confirm persistence, credential-store behavior and whether account identity is reported after login. The interface targets an instance but does not document a separate OS user per instance.
5. Same-account concurrency/quota semantics with OpenAI and T3. Source supports multiple instances/accounts but does not promise shared ChatGPT quota behavior or cross-device sign-in replacement semantics.

Operator decisions after these gates: displayed device identity fields; whether attempts are per device or per provider instance; whether same-device concurrent attempts are blocked; whether login replacement is allowed; offline/stale device presentation and removal; and required Factory enrollment/revocation lifecycle. ADR 0114 covers only Factory-managed Modal sandboxes; its relay proof/configuration session does not answer these arbitrary-device questions.

## Evidence boundary

This research used the pinned v0.1.11 source and documentation only. It did not inspect live credentials, connect to an account or environment, or start a login. Upstream `main` changes independently and is not used to infer pinned behavior.

## Accepted transport decision

The operator confirmed separate device-held Sign-ins, explicit replacement of working logins, online-only attempts, and T3 Connect as the sole transport. Tailscale was considered during research and removed from the feature's plan at final design confirmation. Implementation and live verification of Factory's authenticated management integration remain outstanding.

T3 Connect already provides account-linked environment discovery and connectivity. The chosen route still needs the environment's scoped provider-management authorization. [Pinned remote access guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/remote-access.md#reach-one-machine-several-ways)

Network access to a host and that host's access to Codex are separate concerns: the execution host still needs its own Codex Sign-in. Existing provider egress work in ADR 0122 is a separate scope.

## Agent delegation between machines

The pinned remote-access guide documents Linked environments as a beta that must be enabled in Settings → Labs on both hosts. From the source machine, Settings → Environments → Linked environments creates an explicitly authorized link. Agents can then launch, message, wait on, and stop remote threads. `delegate_task` runs a thread in the destination's matching repository project or an explicitly selected destination project and wakes the parent with its result. Link access limits and the caller's own mode bound remote actions. T3 Connect account discovery alone is not this authorization. [Pinned linked environments guide](https://github.com/pingdotgg/t3code/blob/59651c1761f6c63e9b6056839067066968e6a406/docs/user/remote-access.md#link-another-environment)

For explicit targeting, the operator can name the linked machine in the task prompt. The agent resolves its linked environment ID and supplies `target.environmentId` to `delegate_task`; the tool contract also accepts `target.projectId`. The coordinator's current tool inventory includes destination targeting but does not expose the link-discovery/setup tools, so this session has not established a usable remote link or performed a cross-device task.
