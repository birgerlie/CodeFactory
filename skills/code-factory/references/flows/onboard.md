# Map an existing repository

Start read-only. Identify the Git root, revision, working changes, intended user journey and scope. Read applicable project instructions, decisions, build manifests, tests, CI and recent migrations. In a monorepo identify shared boundaries and sample only the relevant packages. State exclusions.

1. [Trace a journey](understand.md) through the actual code. Map technologies, components, dependency direction, data ownership, authorization, failures and release path.
2. Check [conventions](conventions.md), [pattern status](patterns.md) and [reference implementations](references.md). Run an appropriate safe baseline check or mark it unverified.
3. Identify the highest-impact uncertainty or debt and a reversible first step. For a planned change include an [impact assessment](impact.md).
4. Return a concise project map with evidence and unknowns. When saving is requested, use the [project record](../repository.md) and take the first snapshot after checking the map. Reuse existing documentation. Leave agent instructions untouched unless asked to edit them.
