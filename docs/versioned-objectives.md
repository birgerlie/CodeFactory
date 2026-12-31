# Versioned objectives (PR 1, draft)

This additive SQLite migration leaves all legacy events and edges intact. A new
objective uses the stable existing graph ID `goal:N`; revisions, proposals and
decisions are append-only. No historical goal is activated automatically. Tasks
attached through the existing `task` tool can be included in impact analysis,
including transitive dependents. Approval requires both the expected revision and
unchanged proposed impact; a changed impact requires a fresh proposal. Approval
does not start, stop or authorize execution.

## Owner and agent access

The existing GitHub owner session is the source of owner identity. Open
`/objectives` from the dashboard, choose a project, create a root and children,
then submit a revision proposal and approve or reject it. Owner writes require
the existing same-origin and CSRF checks. An edit is a proposal followed by a
decision, so the owner sees impact before approval.

New MCP tools, registered on the existing local/HTTP transports:

- `list_objectives(project, status?, after?, limit?)`: `after` is the numeric
  event ID of the last objective; results sorted by creation, limit 1–100.
- `get_objective(project, id, include_history?)`: current revision, proposals,
  evidence and affected objective/tasks.
- `propose_objective_change(project, id, expected_revision, patch, rationale,
  evidence_refs)`: patch of existing objective fields; evidence refs are
  project-scoped event IDs. No active revision changes.
- `record_objective_evidence(project, id, expected_revision, baseline,
  candidate, unit, test_version, source)`: report a measurement. It is never
  automatically verified; the event timestamp is UTC.

New MCP tools are disabled unless the server operator explicitly sets
`FACTORY_OBJECTIVE_AGENT_PROJECT` to one configured project. The existing
shared agent key is not a per-agent identity; the new tools record the
server-assigned collective agent identity, not a claimed actor supplied by a
client. Existing legacy graph access is unchanged and is not a confidentiality
boundary. Do not use existing shared credentials for owner approval. Owner
create/decision are web-only until individually scoped client identity is
implemented. Agent proposals currently change existing objectives; proposing
creation of a new objective is not exposed yet.

Example patch: `{"title":"Verify fixture switching","priority":2}`. Status
values: active, paused, achieved, superseded, cancelled. Priority is 1–5
(1 highest). An objective tree has one root, no cycles, and no cross-project
parents. Project ownership comes from the configured GitHub account; agent
scope comes from server configuration, never a JSON actor. Permission errors
and invalid/stale changes are distinct Python/MCP errors.

## Verification and boundaries

Synthetic tests exercise history, legacy task impact, dependent tasks, different
projects, competing approvals, denied agent approval, rejected proposals,
migration from an old schema and transaction rollback. The existing suite
continues to exercise legacy graph, client and pilot flows.

No worker, job, new deploy path, production data migration, verified external
evidence or external owner MCP login is included. No pilot has been activated.
Before PR 2, verify the draft CI and demonstrate the owner flow in an isolated
environment; decide the separate scoped client authentication design.
