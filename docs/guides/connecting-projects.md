# Connecting an Existing Project

Connect one existing GitHub repository explicitly with `modal-sandbox projects connect my-app`. The Project Feature Manifest stays in the Central Config Store; the repository receives only application code and the Factory-Owned Code it adopts. Follow this guide from an operator-controlled machine. For the agent sequence, see the shared [`connect-project` skill](https://github.com/YoungMahesh/software-factory/blob/main/sandboxes/shared/skills/connect-project/SKILL.md).

## Connect and detect

Set up the Modal Sandbox CLI and its required GitHub credentials as described in the [CLI reference](cli.md). Use a bare repository name in `GH_ORG_NAME`:

```bash
modal-sandbox projects connect my-app
modal-sandbox projects detect my-app
```

`connect` registers only `my-app`. `detect` reads its default branch and reports the services evidenced by imported client libraries, features already adopted, stale or behind entries, and unrecognized libraries. It makes no changes. Treat unknown libraries as a question for the operator. `database`, `auth`, and `object-storage` are detectable; `styling`, `mobile`, and `agent-skills` require operator choice. See the command details in the [CLI reference](cli.md#central-config-store-cli-utilities-configenv).

## Confirm and provision

Show the detection report, dependencies, and resource effects to the operator. Ask them to confirm the exact feature list before provisioning. A connection request alone does not approve features.

Provision only confirmed resource-backed features. `auth` needs at least one allowed sign-up email and also requires `database`:

```bash
modal-sandbox projects provision my-app database object-storage
modal-sandbox projects provision my-app database auth --signup-email owner@example.com
```

Provisioning creates empty resources and stores Staging Credentials in the Central Config Store. It moves no existing data. The operator is responsible for planning and performing data movement. Staging Credentials stay out of Development Sandboxes. If an operator needs local staging data, they must explicitly pull `staging.env` to an operator-controlled machine:

```bash
pull-repo-env -r my-app --name staging.env --dest /secure/operator-only/my-app-staging.env
```

Treat that file as secret; keep it outside the repository and outside the sandbox. `projects verify` reads staging values itself from the Central Config Store and must not be run in a sandbox.

For a local database major-version change, the operator first dumps the old database with a compatible PostgreSQL client, retains the backup, starts the synced PostgreSQL 16 service, and restores the project's schemas and data into it. Run factory migrations before project migrations and check the restored application before retiring the old volume. Moving data into staging is a separate operator decision using the explicitly pulled credentials; review the destination and existing data before restoring. Adapting old authentication records to the factory schema also needs a project-specific migration plan. Local application services use local credentials, never the pulled staging file.

## Integrate on a branch

Create a branch in the project repository and install only the confirmed packaged features. Feature package names and versions come from `app-template/features.json`. Compute each GitHub Release URL from its `distribution.repository`, `distribution.tagTemplate`, and `distribution.assetTemplate`; the 1.0.0 web dependency shape is:

```json
"@repo/web": "https://github.com/<distribution.repository>/releases/download/app-template/web/v1.0.0/web-1.0.0.tgz"
```

Replace `<distribution.repository>` with the config value. Use each selected feature's `package` and `version` fields, and derive its tag and asset from the templates. Packages are prebuilt and installed anonymously from GitHub Release tarballs. No registry credentials or `.npmrc` are needed. Use pnpm 12 or newer or npm 11 or newer so the lockfile records both the tarball URL and its integrity hash. A project on pnpm 10 must regenerate its lockfile with pnpm 12.

The alias uses the final segment of the package name: for example, the `database` feature installs as `@repo/db` and `object-storage` as `@repo/storage`. The synced payload assumes the web workspace is `apps/web`; align the project layout with that contract instead of editing payload files. Define root `typecheck`, `build`, and `test` scripts for the project's checks, and a web-workspace `db:migrate` script when adopting the database feature.

Install dependencies from the project root, then synchronize the versioned factory payload files into the checkout:

```bash
pnpm install
modal-sandbox projects sync my-app --dir .
```

With npm, use `npm install` instead. Commit the updated lockfile after changing dependencies; verification later installs from that committed lockfile. `sync` copies the installed packages' payload; do not edit those factory-owned files. Write project-owned glue from the skill's [versioned 1.0.0 reference templates](https://github.com/YoungMahesh/software-factory/tree/main/sandboxes/shared/skills/connect-project/templates/1.0.0) and confirm the contracts against the selected packages. The templates cover web health, styling, database, auth, and object storage. Merge service checks into `/api/health` and retain the project's domain logic while replacing only its own implementation of each approved service.

Use the factory's contract names: `DATABASE_URL`, `RESOURCE_PLANE_CA_CERT`, `BETTER_AUTH_SECRET`, `SIGNUP_ALLOWLIST`, `NEXT_PUBLIC_APP_URL`, and the S3 variables (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL_S3`, `AWS_REGION`, `S3_BUCKET_NAME`). The database workspace uses `db:migrate`; the health handler reports resource checks at `/api/health`. If the project runs a Local Environment with Docker, use a VM Sandbox: Standard Sandboxes cannot run Docker. The local database definition uses PostgreSQL 16, matching the Resource Plane's major version.

Run the project's own tests, typecheck, and production build. Review that the branch contains only approved features, expected tarball URLs and lockfile integrity, unchanged synced payload files, preserved product logic, and no credentials or project feature manifest. Open a pull request and let the operator review and merge it.

## Verify the merged default branch

After merge, run verification from the operator's deploy-capable machine or a Factory Host with deploy credentials. Select features matching the packages in the merged project, or omit the list to check every installed Factory package:

If the project has no auth feature, its Staging Environment is fully public. Explain this and obtain explicit operator agreement before deployment. With auth, confirm the allowed sign-up emails in staging; an empty allowlist closes new registrations.

```bash
modal-sandbox projects verify my-app database object-storage
```

Verification installs from the project's lockfile, runs typecheck, production build, and the project's tests, checks payload files, deploys to the Staging Environment, and requires resource checks to be `ok`. It records each installed Feature Version and `verified_commit` only after every check succeeds. Nothing is recorded from a working branch or before this command succeeds. If the manifest update fails, use the retry receipt printed by the command; do not repeat provisioning or implementation.

`mobile` and `agent-skills` have no package and cannot be newly verified or recorded by this command. Leave them out of its feature list and report that limitation if they are requested; keep existing entries unchanged. This guide's verified adoption flow covers the five packaged features.

The command reads Staging Credentials from the Central Config Store for deployment and is never run inside a sandbox. A sandbox resumed from an older Filesystem Snapshot retains the skills baked into that snapshot; start a sandbox with the current skill when it is needed.
