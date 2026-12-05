# The App Template Is a Set of Separately Versioned Factory Features

**Status**: Accepted; implementation present; rollout/release remains operator-gated. Supersedes the single `app-template` manifest entry and the Applied Template Baseline of [ADR 0102](0102-factory-project-inventory-and-app-template-releases.md); extends [ADR 0134](0134-factory-state-lives-only-in-the-central-config-store.md) and [ADR 0087](0087-app-template-and-scaffolder-integration.md). How features are delivered, and so what a Feature Version is, is amended by [ADR 0137](0137-factory-services-are-delivered-as-prebuilt-packages.md).

A Factory Project adopts, and the Project Feature Manifest records, individual Factory Features rather than one `app-template` baseline. Each feature carries its own version, and a project records only the features it has adopted. The App Template Release keeps identifying the starter content and project files that ship with `web`.

## Context

Connecting an existing repository to the factory should give it only what it needs. A project that keeps its own styling should not carry an unused theme package, and should not count as behind on a feature it never adopted. The template is already built from optional pieces (`--mobile-app`, `--db`, `--auth` and `--skills`, with `overlay-db` and `overlay-auth` folders), and its database code is the code half of the database integration, so one feature covers both. ADR 0134 also says a repository carries only what it needs, which a single all-or-nothing template baseline cannot satisfy.

## Decisions

1. **No `app-template` entry.** The manifest records these feature ids: `web`, `styling`, `auth`, `database`, `mobile`, `agent-skills` and `object-storage`. `web` covers the workspace root, the web app base, the Dockerfile and compose files, the health route and the shared types package. `auth`, `database`, `styling` and `mobile` require `web`; further dependencies are settled when each feature's contract is written. `object-storage` has no template content today, and gains a package of its own ([ADR 0137](0137-factory-services-are-delivered-as-prebuilt-packages.md)).
2. **Versions follow delivery.** A feature's Feature Version is the `major.minor.patch` of the package that delivers it ([ADR 0137](0137-factory-services-are-delivered-as-prebuilt-packages.md)), and it changes only when that feature's code or contract changes. The tree attestation of ADR 0102 now covers only the starter content and project files shipped with `web`. A manifest entry records the version the project has applied.
3. **Evidence or choice decides adoption.** `database`, `object-storage` and `auth` are detected from how the project's code uses them, and the operator confirms the list before anything is provisioned. `styling`, `mobile` and `agent-skills` cannot be detected from code, so the operator chooses them. `web` is the baseline for any project adopting the template.
4. **Verification.** Every feature passes a common gate on the merged default-branch commit: dependency install, typecheck and production build. `database` and `object-storage` also need a live check. The merged commit is deployed to the Staging Environment, and its health route must prove the connection: a database query, or a probe object written, read and deleted.
5. **Existing entries are translated once.** Each existing `app-template` entry becomes entries for the features its release contained, derived from the immutable `1.0.0` tag tree and keeping the entry's `verified_commit`.

## Consequences

- The web base must build without the theme package, so styling can be optional.
- A project that skipped a feature is never reported as behind on it.
- Applied Template Baseline is retired as a term; Feature Version replaces it.

## Considered Options

- **Keep an `app-template` umbrella entry with a list of options.** Rejected: partial adoption would either carry unused code or leave the baseline's meaning unclear.
- **A separate immutable tag per feature.** Rejected: ADR 0137 delivers each feature as a versioned package instead, which gives the same independence without extra tag machinery.
