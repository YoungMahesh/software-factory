---
name: deploy-project
description: Deploy a Factory Project to the Factory Host (live on a subdomain) when the operator asks to put it online, launch it, or deploy it; covers where to run it, the operator's approvals, `projects verify`, and the known failures.
---

# Deploy a Factory Project to the Factory Host

The deploy is `modal-sandbox projects verify <repo> [feature...]`. It installs, typechecks and builds the pushed default branch, deploys it from GitHub to its subdomain, reads `/api/health`, and records the verified features. For the options and what each stage does, read `docs/guides/connecting-projects.md` (verify section) and `docs/guides/applications.md` (deploying); this skill holds the order and the gotchas.

## Where you run it

- In a sandbox launched for the factory repository (`echo $FACTORY_REPOSITORY_SANDBOX` prints `1`), on the operator's machine, or on the Factory Host: run the steps yourself. The sandbox already holds the deploy credentials; the Factory Host needs nothing installed or copied.
- In a project sandbox: do steps 1 to 3, then give the operator the exact step 4 command and stop. A project sandbox holds no deploy credentials by design.
- A factory-repository sandbox launched before the marker existed has no marker; the operator relaunches it from outside.

## Steps

1. **Push.** The default branch on GitHub holds the commit to deploy and `modal-sandbox projects sync <repo> --check --dir <checkout>` is clean. A package the project pins must be a released tarball, never a locally packed one: the deploy builds from GitHub.
2. **Connect and detect.** `modal-sandbox projects connect <repo>`, then `detect <repo>`. A repository that still needs Factory Features follows the `adopt-project` skill first. Done when the operator has confirmed the feature list.
3. **Provision, after the operator approves.** Resources are created only once the operator's approval is recorded. The operator approves on the Decisions page of the Factory Dashboard (the project's page under Projects shows the same decision). Tell them what the decision will create, then continue with everything else while they answer; when the operator says "go ahead" in chat, point them to the page for the one click. Provision as `docs/guides/connecting-projects.md` describes. Done when the provision report says `staging.env` was written.
4. **Verify and deploy.** Run `modal-sandbox projects verify <repo> <feature...>`. The deploy pulls the image CI built for the commit and waits for it (up to about 15 minutes); `--build-on-host` builds on the Factory Host when CI is blocked or unavailable. Done when every requested feature shows `recorded` and the report prints the live URL.
5. **Report** the URL, the recorded features, the sign-up policy (an empty `SIGNUP_ALLOWLIST` closes sign-up; `SIGNUP_OPEN=true` opens it to any email and only on the operator's explicit request), and anything you did not verify.

## When it fails

| What you see | What it means | What to do |
|---|---|---|
| `Project sandboxes are refused` | You are in a project sandbox. | Give the operator the step 4 command. |
| `is encrypted to age1..., but this Staging Key is age1...; they differ` | This sandbox holds an older Staging Key than the Factory Host. | Ask the operator to relaunch the sandbox; the key's public half is in the dashboard under Settings (Host Configuration). |
| `Staging Key is missing` | This is not a factory-repository sandbox, or the key was never set. | Hand the step to the operator. |
| The Resource Plane admin token is rejected | The stored token is stale. | Report it; the operator refreshes credentials in the dashboard. Credentials stay on the machine that already holds them. |
| `No Hosted App image workflow run exists` | The project has no CI workflow for the image yet. | Run `modal-sandbox projects sync <repo>` and push it, or deploy with `--build-on-host`. |
| `Hosted App CI image build failed: <url>` | CI could not build the commit. | Report the run URL; do not deploy around a failing build. |
| `Remote directory exists and is not a git clone; ownership could not be verified` or `Cannot verify ownership of the existing Hosted App` | The host directory is not provably this app's. | Report the path and stop; the directory stays untouched. |

## Boundaries

- Run the factory CLI where it is installed. When a command cannot run where you are, hand the operator the exact command instead of installing tools or copying credentials onto the Factory Host.
- The operator answers decisions in the Factory Dashboard, so the record shows their own answer, even when they ask you not to stop.
- A deploy comes from the pushed repository with `--repo`; there is no folder deploy.
- Every question to the operator is numbered and titled, with a recommended answer worded so "yes" accepts it.

## Report a Problem

When a step fails where it should not, follow [`report-bug`](../report-bug/SKILL.md): name the failing command and its error, say who owns the fix, never print a secret value, and never file an issue on your own. A normal gate, such as "Project sandboxes are refused" or an unapproved decision, is not a bug.
