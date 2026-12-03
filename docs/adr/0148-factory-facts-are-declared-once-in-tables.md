# Factory Facts Are Declared Once in Tables

**Status**: Accepted design; implementation in progress. Realizes principle 12 of `VISION.md`. Parent of [ADR 0149](0149-one-provider-registry.md), [ADR 0150](0150-launch-options-are-declared-once.md) and [ADR 0151](0151-deploy-jobs-are-declared-by-kind.md). Builds on the registry of [ADR 0130](0130-host-configuration-in-the-factory-dashboard.md), the Factory Features of [ADR 0135](0135-app-template-as-separately-versioned-factory-features.md) and the settings sections of [ADR 0145](0145-single-section-settings-sidebar-layout.md).

A maintainer must be able to review and change how the factory works quickly. Where a fact is a branch on a name, a repeated list or a hand-copied documentation table, that means finding every copy. A review of the codebase found the same facts written in several places:

- Provider titles in three modules, credential files in two, automation driver names in a third, and four separate `provider in {"codex", "claude"}` guards.
- One sandbox option (T3 Code, XFCE, React Native and so on) written in the command line parser, the launcher's environment mapping, the Builder's feature flags and three models, a block of `startup.sh`, the image build and the CLI reference.
- Three deployment jobs (Factory Dashboard, Factory Docs, Resources Dashboard) with copies of the same record, state mixin, claim and dispatch-failure methods.
- Each tool added to the sandbox image written in several places in `shared/image.py` (a local path, a remote path, the file list, a `chmod` and one or more symlinks), a file that sits at the 500-line budget.
- The order and resume points of the launch pipeline, and the mapping from failure to HTTP status, written inside control flow.
- `Asia/Kolkata` written in the settings, the quota policy and the automation scheduler.

Other parts already follow the right pattern and are the models to copy: the Host Configuration `REGISTRY` (a table of `Key` entries), `app-template/features.json`, the dashboard's `SETTINGS_SECTIONS` and `SETUP_CHECKLIST_RULES`, and the Comparison areas of [ADR 0142](0142-the-factory-absorbs-better-practices-from-the-projects-it-connects.md).

## Decisions

1. **A Factory Registry is plain typed data.** It is a module-level tuple or mapping of frozen dataclasses (the `Key` entries of Host Configuration are the model). It lives beside the code that interprets it, in the module that owns the concept, behind that module's small public interface. A data file (JSON, as `features.json`) is used only when a consumer that is not Python reads the file directly.
2. **One authority per fact.** Every other copy is derived from the registry when the module loads, or is generated (decision 4). Where derivation is not possible, because the copy is a persisted schema, a TypeScript type or a bash script, an agreement test fails when the copies differ. A fact that is written in two places with neither derivation nor a test is a defect.
3. **A registry validates itself.** Identifiers are unique, every identifier a row refers to exists, and required fields are present. The check runs when the module loads or in a test, so a bad row fails before it ships.
4. **Documentation derives from registries as Generated Blocks.** A page marks a region with `<!-- generated:NAME -->` and `<!-- /generated:NAME -->`. `sandbox.docgen` owns the mechanism: `python -m sandbox.docgen` rewrites the blocks, `python -m sandbox.docgen --check` and `test_generated_blocks_are_current` fail when one is stale, and a `Generator` entry in `sandbox/docgen/_generators.py` names the file, the block and the function that renders it. Prose around a block stays hand-written. A test that only compared a page to code is deleted once a block replaces it. A block never contains a secret value or a project name (principle 1 of `VISION.md`).
5. **Declare behavior, not types.** Pydantic models, persisted records and TypeScript types stay explicit classes that IDEs and reviewers can read. The registry generates behavior (flags, mappings, lists, tables), and an agreement test pins the registry and the explicit types to each other.
6. **Imperative code that stays.** Recovery, rollback and drain logic (`deployments/_pipeline.py`), checksum and wire-format validators (the age key, the SSH key blob, the tunnel token), and Caddyfile rendering are not declarations. They stay as small interpreters beside their tables.
7. **A refactor does not change behavior.** Each slice first writes characterization tests that pin the current output (the launcher's environment for each option combination, a deploy record's JSON, the command list of the image). It changes no command line flag, environment variable, persisted JSON or SQLite shape, or HTTP response, except the new `GET /api/providers` of ADR 0149. A slice that finds it needs such a change stops and reports it.

## What this change applies it to

- **Host Configuration (item 2).** `host_config/_connections.py` repeats the `launch_env` of four registry keys, and `host_config/_pools.py` repeats the `seed_env` of the Sign-in Pool prefix and status secret keys. Both are derived from `REGISTRY`. `DEPLOYMENT_KEYS` in `bootstrap_config.py` is not a copy: it is the table of Bootstrap Configuration, a separate declaration, and it stays its own table. The registered settings and credentials listed in prose in `docs/reference/environment.md` become a Generated Block rendered from `REGISTRY`.
- **Image tools (item 5).** `shared/image.py` becomes a package. A `Tool` table (name, source file, install path, aliases) generates the files, the `chmod` and the symlinks, and the pinned versions sit in one table. The generated layers must equal the current ones.
- **Stages and errors (item 6).** The launch pipeline's stages (status, label, whether a stage can be resumed) become a table that `apps/_pipeline.py` interprets, and the type-to-status mapping of `_outcomes._launch_failure` becomes a table.
- **Defaults (item 8).** The repeated `Asia/Kolkata` becomes two named constants: the factory default timezone and the automation schedule timezone. Automation schedules stay daily and IST-only ([ADR 0147](0147-automation-tasks-outlive-their-authoring-sandboxes.md)); a configurable automation timezone is a separate decision.
- **Documentation (item 7).** The generated-block mechanism of decision 4 is added here. The Host Configuration block comes with the item 2 slice and the CLI option block with the item 3 slice ([ADR 0150](0150-launch-options-are-declared-once.md)).
- **Providers, launch options and deploy jobs (items 1, 3 and 4)** are decided in ADRs 0149, 0150 and 0151.

## Working rules for the slices

The ADRs, `GLOSSARY.md`, `docs/adr/index.md`, `mkdocs.yml` and `readme.md` are edited only by the coordinating thread, so the slices cannot collide on ADR numbers or navigation. Each slice cites principle 12 in its pull request.

## Not decided here

The dashboard's own copies of the launch flag lists (`dashboard/packages/types`), the hard-coded "00:00–06:00 IST" text of `quota-run-history.tsx` against the configurable No-ping Period, and the same pass over `resource-plane/` and `app-template/` are follow-ups.
