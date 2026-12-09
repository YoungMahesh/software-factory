# Factory State About a Project Lives Only in the Central Config Store

**Status**: Superseded by [ADR 0179](0179-factory-project-records-live-in-the-host-project-store.md) for project records on 2026-12-09; the rest of this record remains history. Accepted; implementation present; rollout/release remains operator-gated. Extends [ADR 0102](0102-factory-project-inventory-and-app-template-releases.md) and [ADR 0093](0093-central-config-store-and-dashboard-scratchpad.md).

Everything Software Factory records about a connected Factory Project lives in the Central Config Store, in its Project Feature Manifest. Connected repositories carry no factory declaration, marker or manifest file. The rule behind it: nothing goes into a project's repository unless it gives the project value.

Code that an integration needs, such as a Dockerfile, a compose file, a health route or the template's workspace packages, is application code and stays in the repository. The rule covers factory metadata only.

## Context

While designing how existing repositories adopt factory features, we considered a second file inside the project that declares the features it should receive and their versions, kept alongside the config-store manifest of verified features. We dropped it. What a project needs is read from its code each time the connect flow runs, and what has been integrated and verified is already the manifest's job ([ADR 0102](0102-factory-project-inventory-and-app-template-releases.md)). A declaration would restate those two, add a file to every project, and create a second place that can disagree with the first.

It also keeps the split between a public method and private projects intact. Software Factory's repositories are public, and a project's connection to it is private. A project repository that names the factory or lists its features would reveal that connection.

## Decisions

1. **One source of truth.** The Project Feature Manifest in the Central Config Store is the only record of a project's factory features. No in-repository copy, declaration or marker file is written.
2. **Every feature entry carries `version` and `verified_commit`.** ADR 0102 defined the shape for `app-template` only. The `verified_commit` remains a commit on the project's default branch. Which feature identifiers exist, and what each version means, is decided in later ADRs.
3. **Connecting reads need from code.** Each run of the connect flow detects what the code needs, the operator confirms it, and only confirmed work is provisioned and recorded.

## Consequences

- A re-run re-detects need and re-asks. A feature the operator declined is not remembered.
- A repository on its own does not show that it is a Factory Project; membership is visible only in the Central Config Store.
- A project can be copied or forked without carrying factory metadata.

## Considered Options

- **An in-repository declaration plus a config-store verification record.** Rejected: it duplicates what the code and the manifest already say, and it puts a file in the project that gives the project nothing.
- **An exact copy of the manifest in both places.** Rejected: two sources of truth that drift.
