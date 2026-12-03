# Vision

Why Software Factory exists and which way it is heading. Use it to check new work: a design that pulls against a principle below needs a reason, or a change to this file. This is a seed; a fuller vision comes from a dedicated session.

## Purpose

A factory for creating and modifying other software. It supplies the environments, persistent resources and starter template to build applications, and the means to connect existing projects to them.

## Principles

1. **The method is public; the projects are private.** How the factory works (its tooling, skills, documentation, decisions and glossary) is public and takes its organization and domain from configuration. Which projects it serves, and their environments, stay in the private Central Config Store. No public artifact names a connected project; examples use placeholders.
2. **A project gets only the resources it needs.** Need is shown by how the project's code uses a resource, and the operator confirms it before anything is provisioned. A project that needs a database and no object storage receives only the database.
3. **An integration is recorded only after it verifies.** The factory's own tools, not an agent's say-so, write the record of what a project has received, and only for work that has been checked.
4. **A project's repository carries only what the project needs.** What the factory knows about a project lives in the Central Config Store, not in marker or declaration files inside the project.
5. **The factory is the developer of its projects.** The code that provides a factory service is the same in every project that adopts it and is changed only in the factory, so an improvement reaches every project by upgrade. A project owns only its own logic.
6. **A project stands on its own.** Anyone can clone a project and run it locally from its documented environment variables, with no access to the factory, so a project the factory builds can be open-sourced and used like any other. The clean-room run of `verify` (principle 10) proves it.
7. **The factory evolves with every project it connects.** Before the factory replaces a project's code with its own features, it compares the two. Where the project has the better idea, architecture or convention, the factory adapts to it, in the factory, so the improvement reaches every project by upgrade (principle 5). What the factory absorbs becomes part of the public method and carries no project name or private code (principle 1).
8. **The factory evolves with every problem it meets.** When an agent or operator hits a problem while using the factory and it is likely to happen again, they ask: "Should we modify the codebase?" and propose the change that stops it recurring: a fix, a clearer message, a check or a documented step. The operator decides. A problem that was temporary, or that a change already made has removed or made rare, needs no change. Like any other change to the method (principle 1), the change and the issue that records it name no project, no private detail and no secret value.
9. **Questions to the operator are easy to answer.** When an agent stops to ask a question or to propose a patch, it asks in the format of the `grill-with-docs` skill: every open question of the round is numbered, titled and given with the agent's recommended answer, worded so that "yes" accepts it. The agent looks up any fact it can find itself; only decisions go to the operator.
10. **The factory builds, tests and hosts everything except the product's logic, and the project still runs without it.** The factory writes and maintains the build, test and hosting files, keeps them current, and checks them. They are committed to the project in standard formats under a Factory-owned header, so anyone can clone the project and run it from its documented environment variables. Only what belongs to the factory's own infrastructure stays outside the project and is added when the factory deploys.
11. **The operator decides in the Factory Dashboard.** Decisions that are the operator's (approving what a project receives, confirming a fingerprint or an Absorption Proposal, giving or refreshing a credential, accepting a risk) are taken in the Factory Dashboard, not in a Development Sandbox and not at the Factory Host's command line. The command line stays the engine and the agents' tool. Wherever it asks the operator for judgement or a secret today, that is a gap to close with a dashboard action; until the action exists, an agent asks in the format of principle 9.

## Non-goals

- **Deciding what a project's product does.** The factory supplies environments, resources and a starting point; application features and roadmaps belong to each project.
- **Implicit enrollment.** A repository joins the factory only when an operator explicitly connects it, and connecting it never touches repositories that were not named.
- **A production hosting platform.** The hosted environment the factory provides is a Staging Environment; production is not defined.
