# T3 Code Is Part of Every Development Sandbox

**Status**: Accepted; implementation pending (tracking issue #286). Builds on [ADR 0075](0075-retire-herdr-pi-opencode-agy-in-favor-of-t3.md), [ADR 0114](0114-factory-dashboard-t3-connect.md) and [ADR 0147](0147-automation-tasks-outlive-their-authoring-sandboxes.md). Applies [ADR 0148](0148-factory-facts-are-declared-once-in-tables.md) (principle 12 of `VISION.md`) and amends [ADR 0150](0150-launch-options-are-declared-once.md): T3 Code leaves the table of Launch Options.

T3 Code is how a person and an agent work in a Development Sandbox, and [ADR 0075](0075-retire-herdr-pi-opencode-agy-in-favor-of-t3.md) already consolidated the sandbox's agent tooling into it. It is still an opt-in launch option: `--t3`, with four options that exist only beside it (`--t3-port`, `--t3-ssh-host`, `--t3-usage-volume`, `--no-t3-persist`), and the Builder skips sandboxes launched without it. Automation Runs carry T3 as well, in a separate image that pins T3 again with its own checksum. What the factory relies on is verified against one version only: the T3 Connect contracts ([ADR 0114](0114-factory-dashboard-t3-connect.md)), the protocol calls behind Model Fallback ([ADR 0146](0146-explicit-conversation-model-fallback.md)), the `t3 serve` arguments ([ADR 0076](0076-t3-code-v0-1-11-and-official-antigravity-cli-runtime.md)), the `settings.json` shape and the pairing URL. No compatibility matrix exists.

## Decisions

1. **Every Development Sandbox runs a T3 Code Server.** `--t3` and the four options that depend on it are removed outright, with no deprecated alias, as `--agy`, `--opencode`, `--pi` and `--herdr` were in [ADR 0075](0075-retire-herdr-pi-opencode-agy-in-favor-of-t3.md); a script that still passes one fails with the parser's unknown-option error. Their defaults become fixed: port `3775`, the SSH alias is the sandbox instance name, the history volume is `t3code-usage-v1` and its synchronization is on. A `--testing` sandbox does not synchronize history, so throwaway launches never write into the shared volume; that is a derived rule in the registry, not a flag. T3 implied `--browser`, so headless Chromium is always present and its flag is removed the same way. The registry declares T3's environment, tunnel, startup stages and image layers as unconditional entries, not as a branch on a name.
2. **Existing sandboxes and snapshots are not migrated.** A snapshot made without T3 restores as it was, and the launch log says T3 is absent; the Builder keeps not offering such a sandbox. Every new launch and every new snapshot has T3 in every launch path: the command line, `--remote`, the Factory Dashboard, a restore from a snapshot that contains T3, and the VM runtime. A slice that finds a path where T3 cannot start stops and asks.
3. **On the Factory Host, T3 runs inside the Automation Run containers, and nowhere else.** The containers already carry T3, one per run, isolated from `factory.db`, the Docker socket and the deployment SSH key. No always-on T3 server is added to the host. Deploys and the host-only operator commands (`projects compare decide|file`, `projects verify`) stay operator commands under principle 11 of `VISION.md`, never agent threads.
4. **One pinned T3 version, declared once.** `shared/image/_versions.py` holds the version, the release URL and the SHA-256; the sandbox image and the Automation Runtime image both take it from there and both verify the checksum, and a test fails when they disagree.

The factory-managed delegation default (which model a delegated child uses) is a cost setting, easy to reverse, and is described in `docs/guides/ai-tooling.md`, not decided here.

## Rejected

- **Keeping T3 as an opt-out (`--no-t3`).** The Builder, T3 Connect, Model Fallback and the Automation Runtime all assume a T3 Code Server; an opt-out keeps a second sandbox shape that every one of them must handle.
- **A deprecated `--t3` alias.** A flag that does nothing hides that a script is out of date; failing loudly matches [ADR 0075](0075-retire-herdr-pi-opencode-agy-in-favor-of-t3.md).
- **An always-on T3 server on the Factory Host.** It would put a coding agent beside `factory.db`, the Docker socket and the deployment SSH key, and the host's OS accounts and file permissions are not documented well enough to bound it. The Automation Run containers already isolate. An interactive host server stays a separate decision with its own exposure, runtime mode and sign-in design.
- **A compatibility range with the sandbox and the host allowed to differ.** There is no matrix to define the range, and each contract above was verified against one version.

## Consequences

- Every launch pays for the T3 runtime and browser image layers and three more startup stages. Launches that did not ask for T3 get slower and larger.
- All sandboxes except `--testing` ones mount the shared history volume; concurrent synchronization of it is unchanged from [ADR 0044](0044-t3-code-persistent-usage-and-transcripts-via-modal-volume.md).
- Changing the T3 version is one entry; both images rebuild from it, and the Automation Runtime image is published with the Factory Backend release that carries it.
