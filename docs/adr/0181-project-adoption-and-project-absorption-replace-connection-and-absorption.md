# Project Adoption and Project Absorption Replace Connection and Absorption

**Status**: Accepted; implemented on 2026-12-10. Amends [ADR 0102](0102-factory-project-inventory-and-app-template-releases.md) and [ADR 0138](0138-connecting-an-existing-repository-to-the-factory.md), whose historical wording stays as written. Realizes principles 1, 7 and 11 of `VISION.md`.

The glossary kept **Project Connection** (registration, no code change) separate from **Adoption** (integrating Factory Features). Operators do not experience two processes: the Projects page and the guided skill walk one seven-step workflow, and a registered repository with nothing adopted is simply a Factory Project whose Project Feature Manifest is empty. The split also forced the workflow names to contradict Adoption's own `_Avoid_` line, which said that "connecting" means registration only.

## Decisions

1. **Project Connection is removed.** Registration becomes step 1 of **Project Adoption**, which covers registering a repository and integrating its Factory Features through the seven-step workflow.
2. **The workflow is named once.** **Connection Workflow** becomes **Project Adoption Workflow**, and **Guided Project Connection** becomes **Guided Project Adoption**. The seven step names stay: Connect, Detect, Compare, Confirm, Provision, Integrate, Verify.
3. **The process term is Implementation Comparison.** It replaces the bare **Comparison**, which collided with Commit Comparison and described only six of the ten compared areas as features. **Comparison Report**, `projects compare`, and the Compare step keep their existing names.
4. **Provisioning becomes Resource Provisioning.** The qualifier separates creating Resource Plane resources from sandbox and Launch Request provisioning. `projects provision` and the Provision step keep their existing names.
5. **Factory Project is redefined.** It is a repository registered through Project Adoption, or created by the App Scaffolder. The state "registered, nothing adopted" is a Factory Project with an empty Project Feature Manifest, not a separate term.
6. **Project Absorption names the direction.** The old **Absorption** and **Absorption Proposal** become **Project Absorption** and **Project Absorption Proposal**, and the definitions say the practice flows from the project to the factory, never the project or its code.
7. **The skill is renamed.** `connect-project` becomes `adopt-project`. No other skill is tied to these terms.
8. **Existing CLI, dashboard and API names stay.** `modal-sandbox projects connect`, the Connect step, and the `connected` field of `detect --json` keep their names, as existing UI/API terminology rather than glossary terms.
9. **Accepted ADRs keep their historical wording.** The glossary, `VISION.md`, the readme, the guides and the current skill use the new terms; ADRs 0102 and 0138 are amended by this one, not rewritten.

## Considered Options

- **Keep Project Connection and Adoption separate.** Rejected: it gives one operator workflow two names and leaves no action that stops after registration.
- **Feature Comparison.** Rejected: the checklist covers packages, starter files, payload files, skills, docs and tooling. Only six of the ten areas are Factory Features.
- **Rename the CLI, dashboard and API as well.** Deferred: it would break existing commands and stored records for no gain in meaning, and the glossary already marks those names as existing terminology.
- **Keep Absorption.** Rejected: "Project Absorption" states the direction that readers repeatedly missed.

## Consequences

- A repository connected before or after 2026-12-09 is a Factory Project; an empty manifest is valid.
- The Projects page, the published diagram, the skill and the docs contract all use Project Adoption Workflow and implementation-only labels.
- The glossary no longer has Project Connection, Adoption, Absorption, or an unqualified Comparison or Provisioning entry.
- Existing accepted ADRs still read "connect", "Adoption" and "Absorption" where they record the decision of their time.
- The `adopt-project` skill keeps its integration-only mode and the same Project API.

## Verification

`sandboxes/tests/test_documentation_contracts.py` checks the workflow step order against `_method.WORKFLOW_STEPS`, the shared Agent Skills listing in `docs/index.md`, and the `adopt-project` skill's Comparison and guided-mode rules. `sandboxes/tests/test_projects/test_record_routes.py` checks that `GET /api/projects/skill` serves the renamed file and source URL. The glossary, `VISION.md` and the guides are checked by the documentation tests.
