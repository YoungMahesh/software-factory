---
name: connect-project
description: Connect an existing repository to Software Factory when the operator asks to adopt Factory Features; guide detection, explicit approval, integration on a branch, and post-merge verification.
---

# Connect a Factory Project

Use this skill only after the operator asks to connect a named existing repository. Keep the connection record in the Central Config Store; never add a factory marker or feature manifest to the project.

1. **Connect and inspect.** Run `modal-sandbox projects connect <repo>` for the exact repository the operator named, then `modal-sandbox projects detect <repo>`. Detection is read-only and reports code evidence, existing adopted features, stale or behind entries, and unrecognized client libraries. Treat unclear libraries as questions for the operator.
2. **Get explicit approval.** Present the detected and operator-selected features, their dependencies, and the resources each would create. `database`, `auth`, and `object-storage` can be detected; `styling`, `mobile`, and `agent-skills` require operator choice. The operator confirms the final list before provisioning. Do not infer approval from the connection request.
3. **Provision approved resources.** Run `modal-sandbox projects provision <repo> <resource-features...>` only for confirmed `database`, `auth`, and/or `object-storage` needs. Ask for any required sign-up email for `auth`. Provisioning creates empty resources; it does not move data. Data movement is the operator's responsibility. Staging Credentials remain in the Central Config Store. They never enter the sandbox. If a Local Environment needs them, the operator may explicitly pull `staging.env` to an operator-controlled machine; never ask the agent to pull it.
4. **Integrate on a branch.** Create a project branch. Add only approved Factory Features and their required dependencies. For each packaged feature, resolve its current version, package name, tag and asset from `app-template/features.json` (`distribution.repository`, `distribution.tagTemplate`, `distribution.assetTemplate`, and that feature's fields). Add a dependency under an `@repo/*` alias using the GitHub Release tarball URL; for example, the web 1.0.0 line has this shape:

   ```json
   "@repo/web": "https://github.com/<distribution.repository>/releases/download/app-template/web/v1.0.0/web-1.0.0.tgz"
   ```

   Substitute the literal repository value and templates from `features.json`; do not guess a URL. Downloads are anonymous. Use pnpm 12 or newer, or npm 11 or newer, so the lockfile retains both the URL and integrity hash. A project on pnpm 10 must regenerate and commit its lockfile with pnpm 12. Do not add registry auth, tokens, or `.npmrc` entries.

   Install from the project's lockfile, then run `modal-sandbox projects sync <repo> --dir <project-path>` to copy package payload files. Write project-owned glue from the versioned templates in this skill folder; compare each template with the package's exports and contract before adapting it. Replace the project's own implementation for each approved service with the `@repo/*` package while retaining product and domain logic. Use the factory's names (`DATABASE_URL`, `RESOURCE_PLANE_CA_CERT`, `BETTER_AUTH_SECRET`, `SIGNUP_ALLOWLIST`, `NEXT_PUBLIC_APP_URL`, S3 variable names, `db:migrate`, and `/api/health` checks) instead of emitting aliases. Keep factory payload files unchanged after sync. If the project has a local database, have the operator plan and perform the data migration; align its local database major version with the Resource Plane (PostgreSQL 16). A Local Environment that runs Docker needs a VM Sandbox: Standard Sandboxes cannot run Docker.
5. **Check the branch.** Run the project's own tests, typecheck, and production build. Review the diff for retained domain logic, only approved features, expected package URLs and lockfile integrity, synced payload files, and absence of credentials or project feature metadata. Open a pull request and report its URL to the operator. Stop for the operator to review and merge it.
6. **Verify after merge.** From the operator's deploy-capable machine or Factory Host, run the exact command for the merged features: `modal-sandbox projects verify <repo> <feature...>` (or `modal-sandbox projects verify <repo>` to verify every installed package). Verification deploys and reads Staging Credentials itself, so it never runs in a sandbox. If local staging data is needed, the operator explicitly pulls it outside the sandbox with `pull-repo-env -r <repo> --name staging.env --dest <operator-controlled-path>` and manages that data themselves. Only successful verification of the merged default branch records feature versions and `verified_commit`; nothing is recorded from the branch or before verification.

## Boundaries

- Filesystem Snapshot restores keep the skills baked into the older snapshot. This skill applies only when it is present in the running sandbox.
- A Standard Sandbox cannot run Docker. Run a Docker-backed Local Environment in a VM Sandbox.
- The Staging Environment may contain real data. The operator owns data movement and explicit staging credential pulls; keep both outside the sandbox.
- The Project Feature Manifest in the Central Config Store is the only record of adoption. The project repository contains application code and factory-owned payload, not a connection marker or feature manifest.
