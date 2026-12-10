---
name: create-project
description: Create a greenfield Software Factory application with create-app; recommend and confirm its features and resources from the operator's project description, then scaffold, push, provision and verify using explicit flags.
---

# Create a Factory Project

Use this skill when the operator asks to create a new application. The CLI is authoritative: run `create-app --help` for the current flags and do not duplicate the flag table here. This skill never launches a sandbox; it works in the environment where it is invoked.

1. **Read the description.** Ask for a short description of the app and any features the operator already knows they need. Do not infer approval from the description.
2. **Recommend, then confirm.** Present the recommended template and delivery flags with a one-line reason, using this mapping:
   - mobile, Expo, React Native or a phone app → `--mobile-app`;
   - data, persistence, content or records → `--db` (already default);
   - login, users or private data → `--auth` (default with `--db`, requires the database);
   - file uploads, media or assets → `--provision-s3` (it provisions a bucket; `create-app` does not scaffold storage code, so the app must adopt `@repo/storage`);
   - a Factory Project, collaboration or deployment → `--github`;
   - a Hosted App now → `--deploy` (requires `--github`).
   Ask the operator to confirm or change the list before running anything. Never run a cloud action the operator did not confirm.
3. **Scaffold.** Run `create-app <name> -y` with the confirmed flags, or `create-app <name>` interactively on a terminal. Pass the explicit `--github`, `--provision-db`, `--provision-s3` and `--deploy` flags. `create-app` never launches a sandbox. Auth defaults on with the database; `--no-db` disables both unless `--auth` is passed with `--no-db`, which is refused.
4. **Use the generated environment.** With auth, `.env` and `.env.example` contain `SIGNUP_OPEN=true` for local development. Before a public deployment, set it false and list the allowed emails in `SIGNUP_ALLOWLIST` (ADR 0139). Local database and S3 values stay local; provisioning writes only `staging.env`.
5. **Enroll and provision when the environment allows it.** `--github` creates and pushes the repository, records the locally verified features, and enrolls the project. `--provision-db` and `--provision-s3` require `--github`; they write Staging Credentials only to `staging.env`. If the environment does not hold the Resource Plane admin token or the Staging Key, do not improvise: print the exact `modal-sandbox projects provision` and `modal-sandbox projects verify` commands for the operator to run on the Factory Host or in a sandbox launched for the `software-factory` repository.
6. **Provision auth separately.** `create-app` never provisions auth. After `--github`, run `modal-sandbox projects provision <repo> auth` when this environment holds the admin token and the Staging Key. Staging sign-up is open by default (`SIGNUP_OPEN=true`); pass `--no-signup-open` with one or more `--signup-email` values to restrict it.
7. **Verify after deployment.** Database, auth and object-storage stay pending until `modal-sandbox projects verify <repo> <features...>` passes the staging deployment and health gate. Run it from the operator's machine, the Factory Host, or a sandbox launched for the `software-factory` repository; never from a project sandbox. Report the repository URL, what is local-only, what is provisioned, and the exact remaining command.

## Boundaries

- The App Template blueprint is `app-template/`; sandboxes receive `/opt/app-template`.
- A local-only scaffold creates no GitHub repository and no Factory Project.
- The app sandbox never holds the Resource Plane admin token, the Staging Key or `staging.env`; never ask for them or pull them for project code.
- Cloud operations are not one transaction. If a step fails, inspect what already exists before retrying, and never delete resources without the operator's approval.

## Report a Problem

When a step fails where it should not, follow [`report-bug`](../report-bug/SKILL.md): name the failing command and its error, say who owns the fix, never print a secret value, and never file an issue on your own. A normal gate is not a bug.
