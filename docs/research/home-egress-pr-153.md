# PR #153 salvage notes: Home Routing and Tailscale

**Inspected:** 2026-11-30  
**PR:** [#153 — feat(home-routing): research residential egress and T3 delegation defaults](https://github.com/YoungMahesh/software-factory/pull/153)  
**Inspected head:** `ee75350ebe908ae9fac4e434a9b40921371d1f09` (base `main`)

This is a focused recovery note, not a code review. PR read data showed the PR open and mergeable, with no checks, conversation comments, or review threads returned. The PR description's checked boxes are author claims, not verification evidence.

## Useful material to retain

- **Residential-IP claim is carefully qualified.** [residential-ip-ai-usage.md](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/docs/research/residential-ip-ai-usage.md) distinguishes sign-in/access and route-sensitive failures from subscription quota, and records mixed first-person reports. Its useful conclusion is that home egress may improve access for particular routes; it does not establish a general quota multiplier.
- **Tailscale integration facts are a strong implementation research checklist.** [tailscale-integration-facts.md](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/docs/research/tailscale-integration-facts.md) covers OAuth-client enrollment vs per-device OAuth Apps, fresh sandbox identities, snapshots, userspace HTTP proxying, end-to-end probes, fallback boundaries, and validation still needed. These are reusable technical considerations, subject to the current product decisions below.
- **Capacity research is a useful source list and accounting model.** [tailscale-capacity-limits.md](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/docs/research/tailscale-capacity-limits.md) separates tagged resource allowances from ephemeral node-minutes and cautions that local counts are not account billing state. Re-check live plan details before implementation.
- **The dashboard design interview is evidence of prior decisions, not current spec.** [tailscale-dashboard-design.md](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/docs/research/tailscale-dashboard-design.md) preserves valuable mechanics: a sandbox-local identity, credentials retained on the Factory Host, avoiding snapshots of live Tailscale identity, opt-in for existing sandboxes, graceful connection draining, visible route state, and cleanup restricted to managed nodes.

Especially useful mechanics to carry into the next design round:

- Keep a stable localhost HTTP proxy endpoint for native Claude/Codex, and change the proxy's routing policy behind it. Global T3 proxy variables risk routing unrelated providers or tool subprocesses; a provider-destination policy and explicit subprocess integration still need verification.
- Existing Codex login builds an explicit environment containing only HOME, CODEX_HOME, and PATH in `sandboxes/sandbox/codex_login/_rpc.py`; merely adding proxy variables to the host service environment will not cover this subprocess. Current Writing Model dispatch also uses provider quota adapters. These are concrete integration seams, not a routing implementation.
- CONNECT connection counts are not inference-request counts. A single encrypted HTTP/2 or WebSocket connection can carry several operations. Keep route observations separate from quota, prompts, and response contents.
- The PR proposes 30 days of connection history and a global header switch. Those were decisions in the older interview, not automatically accepted in the present session.

Rechecked current primary sources on November 30, 2026: [Tailscale pricing](https://tailscale.com/pricing) separates tagged-resource allowances from ephemeral-resource minutes, and [ephemeral-node documentation](https://tailscale.com/docs/features/ephemeral-nodes) applies different accounting after four hours. The pricing FAQ currently says the relevant hard limits/overages are not yet enforced. Account-specific allowances remain unknown. Do not interpret unlimited personal devices as unlimited automated sandbox resources, or promise a fixed free sandbox capacity.

## Current agreed direction takes precedence

The PR design predates or conflicts with the current agreed Android-first direction in several places:

- The current path is **Android phone → VPS → Modal direct**. The PR's design assumes an explicitly configured home exit device and describes direct Modal fallback; it does not model the phone as the preferred, mobile gateway or the VPS as the intermediate fallback.
- Keep **native Claude/Codex credentials in Modal profile volumes**. The gateway routes encrypted provider traffic and does not own/copy provider OAuth. This is compatible with the integration research's credential separation.
- Fallback is automatic; **return to the preferred phone is manual**. The PR design instead says successful recovery probes automatically restore home routing for new connections.
- Apply routing to **provider traffic only**. Do not generalize its glossary wording (“Claude and Codex traffic from Development Sandboxes and the Factory Host”) into a broader routing scope without preserving the agreed provider-only boundary.
- Keep **T3 Connect independent** of egress; the Android research correctly explains that T3 Connect is control/remote-access transport, not an outbound provider proxy.
- Direct sandbox-to-phone traffic is the intended gateway path. Automatic ephemeral per-sandbox enrollment appears in research/design as a feasible candidate, but is not implemented here.
- The current default is the preferred phone for **new sandboxes**; changing an existing sandbox requires an explicit action. The PR's dashboard prose has related new/existing-sandbox controls, but its global switch and automatic recovery rules should not be carried forward as settled.

## Does this PR implement executable Tailscale routing?

**No.** The diff adds research/design documents, but no Tailscale client, enrollment API, route/proxy configuration, provider-specific transport integration, phone onboarding, egress probe, or fallback state machine. The research itself says live verification remains outstanding.

The production-code changes are elsewhere in scope: [launcher.py](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/sandboxes/sandbox/launcher.py) installs the T3 runtime for snapshot launches; [image.py](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/sandboxes/shared/image.py) replaces binary patching with a pinned T3 source build. [settings.py](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/sandboxes/shared/t3_runtime/settings.py) supplies T3 delegation defaults, while [runtime.patch](https://github.com/YoungMahesh/software-factory/blob/ee75350ebe908ae9fac4e434a9b40921371d1f09/sandboxes/shared/t3_runtime/runtime.patch) modifies the T3 runtime. These changes concern T3 behavior, not packet routing.

## Unrelated changes to exclude from egress salvage

The most substantial implementation is Factory-specific T3 delegation routing: omitted delegation targets default to Codex `gpt-6-luna` with `xhigh`, with Claude Haiku as a preflight fallback. It is implemented in `sandboxes/shared/t3_runtime/runtime.patch` and configured by `sandboxes/shared/t3_runtime/settings.py`; `docs/guides/ai-tooling.md` documents it. The patch also carries T3 runtime, SSH-host, and provider-order work. Do not treat any of this as Tailscale/provider network routing. The residual model/provider patch is Haiku 5.5; it is separate from the current delegation default requirement and must not be imported accidentally.

After this inspection, the operator requested updating the working branch to `origin/main`. It fast-forwarded from `83d59d6` to `51a3d4d`. That main commit supplies provider-specific delegation instructions (Codex Luna and Claude Haiku) through managed configuration; it does not rebuild T3 or implement the PR's cross-provider fallback. The PR's custom runtime work is therefore not the current implementation path for delegation defaults either. This does not change the immutable PR-head findings above.

## Source pointers

- Current agreed Android and credentials context: [home-egress-android.md](home-egress-android.md), [home-egress-theo.md](home-egress-theo.md).
- PR documents: `docs/research/residential-ip-ai-usage.md`, `docs/research/tailscale-capacity-limits.md`, `docs/research/tailscale-dashboard-design.md`, `docs/research/tailscale-integration-facts.md`.
- Relevant PR implementation paths: `sandboxes/shared/t3_runtime/runtime.patch`, `sandboxes/shared/t3_runtime/settings.py`, `sandboxes/shared/t3_runtime/build.sh`, `sandboxes/sandbox/launcher.py`, `sandboxes/shared/image.py`.
