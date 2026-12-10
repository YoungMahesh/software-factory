# Comparison Report format

The file you give `modal-sandbox projects compare save <repo> <report-file>`, as YAML or JSON. Keep it outside the project's checkout: the report is private and stored only in the Factory Project Store. `save` lists every problem at once; fix them all and save again.

```yaml
compared_commit: "0123456789abcdef0123456789abcdef01234567"
areas:
  - area: web
    verdict: same
    reason: "Both expose a health route that reports one check per service."
  - area: styling
    verdict: factory-better
    reason: "The factory keeps its design tokens in one theme file."
  - area: auth
    verdict: project-better
    reason: "Sessions are revoked when a password changes."
    evidence: "Sign in on two devices, change the password on one, and the other device stays signed in with the factory's version."
  - area: db
    verdict: project-better
    reason: "Migrations are checked by a test that applies them twice."
  - area: tooling
    verdict: differs-equal
    reason: "A different test runner with the same coverage."
proposals:
  - area: auth
    title: "Revoke sessions on password change"
    criterion: safer-default
    evidence: "A user signs in on two devices and changes the password on the first. The second device keeps a valid session until it expires. A test that changes the password and then reads the session of the second device shows the difference."
    generality: "Every project that adopts auth lets users change a password, and every one of them should end other sessions when it changes."
  - area: db
    title: "Test that migrations can be applied twice"
    criterion: tests
    evidence: "A test applies every migration to an empty database, applies them again and expects no error and no change. The factory's package has no such test."
    generality: "Every project that adopts the database feature runs migrations on each deploy, so a migration that fails on a second run breaks any of them."
```

## Rules

- `compared_commit` is the full lowercase SHA of the default-branch commit you compared (`modal-sandbox projects detect <repo> --json` prints it as `commit`; the plain output shows only its first 12 characters).
- `areas`: one finding per area, at most once each, only for an area that has a counterpart in the project. Area ids are the ones `projects compare areas` prints: `web`, `db`, `auth`, `storage`, `styling`, `template`, `payload`, `skills`, `docs`, `tooling`. `verdict` is `same`, `factory-better`, `project-better` or `differs-equal`. `reason` is required (at most 300 characters); `evidence` is optional (at most 1000).
- `proposals`: at most five. A proposal's area needs a finding with verdict `project-better` or `differs-equal`. A `criterion` is exactly one of:
  - `removes-dependency`: the same behavior with fewer dependencies or less code.
  - `safer-default`: a safer default, or a failure the factory's version has, shown by a scenario or test.
  - `tests`: tests the factory lacks.
  - `contracts`: fits the factory's service contracts, or improves them without breaking projects.
- A proposal has `title` (at most 80), `criterion`, `evidence` (a generic scenario or test, at most 2000) and `generality` (why every project that adopts the feature gains, at most 600). Leave out `id`, `status` and `issue_url`: the id is derived from the area and the title (`auth-revoke-sessions-on-password-change`), and the tool records the status.
- Keep each remaining idea as a note in its area's `reason` or `evidence`.

## Writing the public text

The title, area, criterion, evidence and generality of a proposal become a public issue, composed by the tool and nothing else. Write them in the factory's own words, with invented example names, as a scenario any project could have. The project's name, code, comments and any secret stay out of them, and so do its table, route and component names. `projects compare check` refuses a name, copied text or a secret value; a refused proposal is edited here, saved again and checked again.
