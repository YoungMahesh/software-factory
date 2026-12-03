# Deploy Jobs Are Declared by Kind

**Status**: Accepted design; implementation pending. Applies [ADR 0148](0148-factory-facts-are-declared-once-in-tables.md) (principle 12 of `VISION.md`) to deployment jobs. Builds on [ADR 0112](0112-factory-host-deployment-backend.md) and [ADR 0105](0105-combined-factory-backend-and-dashboard-deployment.md).

The Deployment Backend runs three kinds of job: the Factory Dashboard, the Factory Docs and the Resources Dashboard. Each has its own record model, conflict error, state mixin (`create`, `get`, `latest`, `update`) and, in `deployments/_state.py`, its own `claim_*_deployment` and dispatch-failure methods. A comparison of the Docs and Resources mixins shows that only the labels, identifier prefix, storage subdirectory, conflict wording and a few extra record fields differ. The shared mechanics already live in `_deploy_state.py` (`create_deploy_job`, `get_deploy_job`, `get_latest_deploy_job`, `update_deploy_job`), so each kind adds a thin wrapper around the same calls.

## Decisions

1. **`sandbox/deployments/_kinds.py` holds `DEPLOY_KINDS`**: a tuple of `DeployKind` entries (`dashboard`, `docs`, `resources`). An entry declares the kind's `name`, record class, conflict error class, storage `subdir`, identifier prefix, the noun used in conflict and missing-record messages, and the queued label. The existing record classes and error classes keep their names and fields, so the JSON already stored on the deployment state volume and every API response are unchanged.
2. **One generic accessor replaces the per-kind mixins.** `DeployJobs(store, kind)` provides `create`, `get`, `latest`, `update`, `claim` and `fail_dispatch` once. `DeploymentState` and the Factory state store expose it (`jobs(kind)`). Callers of the old per-kind methods (the API routes, the workers, the command line and the tests) move to it, and the repository does not keep one-line aliases for them.
3. **The executors stay imperative.** `execute_docs_deploy`, `execute_resources_deploy` and the dashboard execution are different sequences of steps, with draining, recovery and rollback ([ADR 0148](0148-factory-facts-are-declared-once-in-tables.md) decision 6). Admission and the maintenance gate are not touched.
4. **Adding a deploy target** is then one `DeployKind` entry, one record class, one executor and its route. If the trigger, get and latest routes can be registered from the table while keeping the published OpenAPI identical (the control-plane API table in the documentation is checked against it), the slice does that too; otherwise the routes stay as written.
5. **No external change.** Identifier prefixes, queued labels, conflict messages, status values, the stored JSON and the claim semantics are unchanged. Characterization tests pin them for each kind before the refactor.

## Rejected

- **A single record model with an optional field for each kind's extras.** It changes the stored JSON and loosens each kind's typed record.
