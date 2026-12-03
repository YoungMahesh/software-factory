# Launch Options Are Declared Once

**Status**: Accepted design; implementation pending. Applies [ADR 0148](0148-factory-facts-are-declared-once-in-tables.md) (principle 12 of `VISION.md`) to what a Development Sandbox can be launched with. Builds on [ADR 0013](0013-unified-sandbox-runner.md) and [ADR 0121](0121-explicit-sandbox-selection-replaces-prime-sandbox.md) (Sandbox Features).

A switch such as T3 Code, XFCE or React Native is written in many places:

- the command line parser (`cli.py`, 27 options);
- the request model (`LaunchRequest` in `core.py`) and the response model;
- the launcher's mapping from the request to environment variables, tunnel ports and volumes (`launcher.py`, 490 lines and close to the 500-line budget);
- the Builder's matching set `FEATURE_FLAGS` and the `SandboxFeatures` and `FeatureRequirements` models (`apps/_features.py`), which repeat the same booleans;
- one `ENABLE_*` block (some in several phases) in the 1,390-line `startup.sh`;
- the image build for options that add layers;
- the hand-written option list of `docs/guides/cli.md`, kept honest by a documentation test.

## Decisions

1. **`sandbox/launch_options/` holds the registry**: `LAUNCH_OPTIONS`, a tuple of `LaunchOption` entries. An entry declares:
   - `name` (the `LaunchRequest` field) and `flag` (the command line option);
   - `kind` (a switch or a value), its default and its one-line help text;
   - `env`: the variables the launcher sets when the option is active, each as a constant or the option's value;
   - `ports`: where the option takes its encrypted tunnel port, if it has one;
   - `requires` and `implies`: the options it depends on or turns on;
   - `matched`: whether the Builder matches on it, which makes it a Sandbox Feature (the glossary term is unchanged; the Sandbox Features are the matched options);
   - `stage` and `image_layers`: the startup stage it enables and the optional image layers it adds, used by the second slice (decision 5).
2. **Models stay explicit.** `LaunchRequest`, `LaunchResponse`, `SandboxFeatures` and `FeatureRequirements` remain written classes. An agreement test asserts that the registry names equal the `LaunchRequest` fields and that `FEATURE_FLAGS` equals the options marked `matched`.
3. **The parser and launcher interpret the registry.** The command line builds its launch-option arguments from it; options that are not launch options (`--remote`, `--snapshot`, `--from-snapshot`, `--endpoint-url`, `--terminate`, `--snapshot-ttl`, `--snapshot-timeout`, `--no-ssh-config`) stay written. The launcher applies every option whose effect is a plain environment variable, tunnel port or volume from the registry, and keeps a small named hook for each effect that is not (the derived T3 persistence setting, the VM memory and swap values, the Cloudflare decision). `launcher.py` ends smaller than it is now.
4. **The CLI reference derives from the registry.** `docs/guides/cli.md` holds a Generated Block `launch-options` with each flag, default and help text, and the launch-options part of `test_cli_options_have_reference_entries` is deleted ([ADR 0148](0148-factory-facts-are-declared-once-in-tables.md) decision 4).
5. **Startup stages and image layers come second.** `startup.sh` stays bash, but each optional block moves to a stage script under `sandboxes/shared/startup.d/`, selected and ordered by the registry through the same `ENABLE_*` variables the launcher sets today, so existing launches and Filesystem Snapshots behave as before. Phase names and their order (for example `prepare`, `services`, `finish`) are declared once, and an option may contribute a script to several phases, as T3 Code does today. The image build adds each option's `image_layers` from the registry. This slice waits for the image-tools slice of [ADR 0148](0148-factory-facts-are-declared-once-in-tables.md), because both edit the image build.
6. **No external change.** Command line flags and defaults, environment variable names, the request and response JSON, and startup behavior are unchanged. A characterization test pins the launcher's environment, ports and volumes for the combinations of options before the refactor. The startup slice is verified by `bash -n`, stage-order tests and one live `modal-sandbox --testing --repo software-factory` launch, terminated at once.

## Rejected

- **Generating `LaunchRequest` from the registry** (see [ADR 0148](0148-factory-facts-are-declared-once-in-tables.md) decision 5).
- **Replacing `startup.sh` with a Python boot sequence.** It runs inside the sandbox before Python tooling can be assumed, and it must keep working for historical snapshots.

## Not decided here

The dashboard keeps its own copies of the flag lists in `dashboard/packages/types` and the Builder draft files. Serving the registry to the dashboard, as [ADR 0149](0149-one-provider-registry.md) does for Providers, is a follow-up.
