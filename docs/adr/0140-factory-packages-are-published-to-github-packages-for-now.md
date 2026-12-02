# Factory Packages Are Published to GitHub Packages for Now

**Status**: Superseded by [ADR 0141](0141-factory-packages-are-distributed-as-release-tarballs.md) before implementation; kept as the record of the GitHub Packages probe. Amended [ADR 0137](0137-factory-services-are-delivered-as-prebuilt-packages.md) (decision 1: where the packages are published, and so the scope and the release workflow).

[ADR 0137](0137-factory-services-are-delivered-as-prebuilt-packages.md) delivers Factory-Owned Code as prebuilt packages and says they are published on the public npm registry. The operator has decided not to use npm for now, and to publish through GitHub instead. Everything else in ADR 0137 stands: the packages are prebuilt, projects import `@repo/<service>`, a Feature Version is the package version, and nothing is published until the operator enables it.

## Decisions

1. **Registry and scope.** The packages are published to GitHub Packages, `https://npm.pkg.github.com`, under the scope `@sfactory0`. GitHub requires the scope to be the account that owns the repository, which here is the `sFactory0` organization, and a package name is therefore `@sfactory0/<name>`. The registry URL and scope are recorded once, in a `registry` block of `app-template/features.json`, so that a later move changes that block and the package names, and nothing else.
2. **Publishing uses the workflow's own token.** The release workflow publishes with the built-in `GITHUB_TOKEN` and the `packages: write` permission. No publish token is stored anywhere, and there is no `NPM_TOKEN`. The workflow still builds, tests and checks that the tarball is prebuilt, still publishes only for a tag `app-template/<name>/vX.Y.Z` whose version matches the package and the registry, and still runs `npm publish --dry-run` unless the repository variable `APP_TEMPLATE_PUBLISH` is exactly `true`. It publishes with `--provenance`, which GitHub Packages accepts.
3. **Packages name the repository that publishes them.** Each `package.json` has `repository.url` set to the `sFactory0/software-factory` repository, because provenance and GitHub's link between a package and its repository require the match, and `publishConfig.registry` set to the registry above. This replaces the public mirror's URL for these packages only.
4. **Installing needs a token.** GitHub Packages refuses anonymous reads, even for a package published from a public repository, and does not accept fine-grained personal access tokens. A project that installs the packages carries an `.npmrc` that maps the scope to the registry and reads the token from the environment, never a literal one:

   ```text
   @sfactory0:registry=https://npm.pkg.github.com
   //npm.pkg.github.com/:_authToken=${NODE_AUTH_TOKEN}
   ```

   `NODE_AUTH_TOKEN` holds a classic personal access token with `read:packages`, or the `GITHUB_TOKEN` of a workflow in the same organization that has been given access to the packages. That `.npmrc` is a payload file of `web` (ADR 0137 decision 3). A Docker build receives the token as a build secret, never as a build argument or a layer. The token is not a Staging Credential and never goes into a project repository or the Central Config Store. Where each environment (the operator's machine, the Factory Host, a sandbox) obtains it is decided by the slice that needs it, and none of them may commit it.
5. **The way back.** Project source imports `@repo/*`, so only dependency lines and the `.npmrc` name the registry. Moving to the public npm registry later changes the `registry` block, the package names and the release workflow, adds no project source change, and removes the `.npmrc` payload. The npm organization `anv-sf` is already claimed for that day.

## Evidence

A throwaway workflow on a scratch branch (deleted afterwards) published one probe package, installed it, and removed it, on 2026-12-02.

- `npm publish --access public` to `npm.pkg.github.com` under `@sfactory0` succeeded with the workflow's `GITHUB_TOKEN` and `packages: write`, with no stored secret. A second version published with `--provenance` also succeeded and was written to the transparency log.
- Installing under an alias, `@repo/probe@npm:@sfactory0/<name>@<version>`, worked with an `.npmrc` as in decision 4, and the lockfile recorded the GitHub Packages tarball URL and its integrity hash.
- Anonymous requests for the package document and the tarball returned HTTP 401, and an anonymous `npm install` failed with `E401`, although the repository is public.
- The workflow deleted both probe versions with `actions/delete-package-versions` and `GITHUB_TOKEN`. A package version published by mistake can therefore be removed, which the public npm registry does not allow.
- The factory's own GitHub token is a fine-grained personal access token. It cannot list or publish packages (HTTP 403), so publishing happens only from the workflow.

Not tested: a Docker build that installs the packages with a build secret, installing with a classic personal access token from outside Actions, and installing from a workflow in another repository of the organization.

## Consequences

- Principle 6 of `VISION.md` says anyone can clone a project and run it with no access to the factory. Until the packages move to the public npm registry, installing a project's dependencies needs a GitHub token that can read these packages, so a project cannot be cloned and run by a stranger the way principle 6 intends. This is accepted for now and is the reason decision 5 keeps the way back cheap.
- Every environment that runs `pnpm install` for a connected project needs `NODE_AUTH_TOKEN`: the operator's machine, the Factory Host that builds the image in `deploy-app` and `verify`, and a sandbox that works on the project. A missing token must fail with a message that names it.
- A fine-grained token cannot be used for any of this, so the operator provides a classic one with `read:packages` only.
- No npm account or publish token is needed, so there is no long-lived credential whose compromise would reach every project at its next upgrade. The remaining exposure is write access to the `sFactory0/software-factory` repository, which can already change the packages.

## Considered Options

- **Publish to the public npm registry (ADR 0137).** Deferred by the operator, not rejected. It keeps anonymous installs and is the way back in decision 5.
- **Install from Git tags with the compiled output committed.** Rejected: it puts build output in the repository history and gives no registry version or integrity metadata.
- **A self-hosted registry.** Rejected: it adds a service to run and a credential to manage for no benefit over GitHub Packages.
