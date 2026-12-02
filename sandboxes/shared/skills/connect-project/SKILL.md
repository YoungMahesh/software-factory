---
name: connect-project
description: Connect an existing repository to Software Factory when the operator asks to adopt Factory Features; guide detection, explicit approval, integration on a branch, and post-merge verification.
---

# Connect a Factory Project

Use this skill only after the operator asks to connect a named existing repository. Keep the connection record in the Central Config Store; never add a factory marker or feature manifest to the project.

1. **Connect and inspect.** Run `modal-sandbox projects connect <repo>` for the exact repository the operator named, then `modal-sandbox projects detect <repo>`. Detection is read-only and reports code evidence, existing adopted features, stale or behind entries, and unrecognized client libraries. Treat unclear libraries as questions for the operator.
2. **Get explicit approval.** Present the detected and operator-selected features, their dependencies, and the resources each would create. `database`, `auth`, and `object-storage` can be detected; `styling`, `mobile`, and `agent-skills` require operator choice. The operator confirms the final list before provisioning. Do not infer approval from the connection request.
3. **Provision approved resources.** Run `modal-sandbox projects provision <repo> <resource-features...>` only for confirmed `database`, `auth`, and/or `object-storage` needs. For auth, ask for allowed sign-up emails and pass each using `--signup-email`; an empty allowlist closes sign-up. Provisioning creates empty resources; it does not move data. The operator plans and performs data movement outside the sandbox, using explicitly pulled credentials only when needed for that transfer. Staging Credentials remain in the Central Config Store and never enter the sandbox; never ask for them or pull them for the agent. Local services use local values.
4. **Integrate on a branch.** Create a project branch. Add only approved Factory Features and their required dependencies. For each packaged feature, resolve its current version, package name, tag and asset from `app-template/features.json` (`distribution.repository`, `distribution.tagTemplate`, `distribution.assetTemplate`, and that feature's fields). Add a dependency under an `@repo/*` alias using the GitHub Release tarball URL; for example, the web 1.0.0 line has this shape:

   ```json
   "@repo/web": "https://github.com/<distribution.repository>/releases/download/app-template/web/v1.0.0/web-1.0.0.tgz"
   ```

   Substitute the literal repository value and templates from `features.json`; do not guess a URL. Downloads are anonymous. Use pnpm 12 or newer, or npm 11 or newer, so the lockfile retains both the URL and integrity hash. A project on pnpm 10 must regenerate and commit its lockfile with pnpm 12. Do not add registry auth, tokens, or `.npmrc` entries.

   Run `pnpm install` or `npm install` to update and commit the lockfile after changing dependencies, then run `modal-sandbox projects sync <repo> --dir <project-path>` to copy package payload files. The payload assumes the web workspace is `apps/web`; adapt the project layout and root scripts to that contract instead of editing the payload. Dependency aliases use the package name's last segment (`database` uses `@repo/db`, `object-storage` uses `@repo/storage`). Write project-owned glue from the linked versioned templates below; compare each template with the selected package's exports and contract before adapting it. Replace the project's own implementation for each approved service while retaining product and domain logic. Use the factory's names (`DATABASE_URL`, `RESOURCE_PLANE_CA_CERT`, `BETTER_AUTH_SECRET`, `SIGNUP_ALLOWLIST`, `NEXT_PUBLIC_APP_URL`, S3 variable names, `db:migrate`, and `/api/health` checks). If the project has a local database, have the operator dump and restore its data when aligning its major version with the Resource Plane (PostgreSQL 16). A Docker-backed Local Environment needs a VM Sandbox: Standard Sandboxes cannot run Docker.
5. **Check the branch.** Run the project's own tests, typecheck, and production build. Review the diff for retained domain logic, only approved features, expected package URLs and lockfile integrity, synced payload files, and absence of credentials or project feature metadata. Open a pull request and report its URL to the operator. Stop for the operator to review and merge it.
6. **Hand off verification after merge.** Give the operator the exact command with the repository and selected packaged feature names substituted: `modal-sandbox projects verify <repo> <feature...>` (or `modal-sandbox projects verify <repo>` for every installed package). Without auth, the Staging Environment is fully public: explain that and get explicit agreement before deployment. With auth, confirm the staging sign-up allowlist with the operator. Verification deploys and reads Staging Credentials itself, so it runs only from the operator's deploy-capable machine or Factory Host, never in a sandbox. If data transfer requires credentials, the operator explicitly pulls them outside the sandbox with `pull-repo-env -r <repo> --name staging.env --dest <operator-controlled-path>`. Only successful verification of the merged default branch records feature versions and `verified_commit`; nothing is recorded from the branch or before verification.

## Versioned glue references

Read the reference for every selected feature before editing glue: [web health](templates/1.0.0/web.md), [database and migrations](templates/1.0.0/database.md), [authentication](templates/1.0.0/auth.md), [styling](templates/1.0.0/styling.md), and [object storage](templates/1.0.0/object-storage.md). These references cover package version 1.0.0; another version requires its own contract review.

`mobile` and `agent-skills` have no package and cannot be recorded by the current `projects verify` command. Report that limitation if new adoption of either is requested; do not pass those names to verification or claim them as completed. Preserve any existing manifest entries.

## Boundaries

- Filesystem Snapshot restores keep the skills baked into the older snapshot. This skill applies only when it is present in the running sandbox.
- A Standard Sandbox cannot run Docker. Run a Docker-backed Local Environment in a VM Sandbox.
- The Staging Environment may contain real data. The operator owns data movement and explicit staging credential pulls; keep both outside the sandbox.
- The Project Feature Manifest in the Central Config Store is the only record of adoption. The project repository contains application code and factory-owned payload, not a connection marker or feature manifest.
