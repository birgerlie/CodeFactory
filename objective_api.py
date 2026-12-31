"""New MCP tools; the shared agent transport never grants owner authority."""
import os

import objectives


def _agent(project):
    # Disabled by default. The legacy shared agent key has no per-client identity.
    # An operator may explicitly enable one project for the new read/proposal tools.
    if not project or project != os.environ.get("FACTORY_OBJECTIVE_AGENT_PROJECT"):
        raise PermissionError("Objective tools are not enabled for this project")
    return objectives.agent_identity(project)


def list_objectives(project: str, status: str | None = None,
                    after: int = 0, limit: int = 100) -> list[dict]:
    """List versioned objectives in the explicitly enabled agent project."""
    return objectives.list_objectives(_agent(project), project, status, after, limit)


def get_objective(project: str, id: str, include_history: bool = False) -> dict:
    """Read current objective, proposal history and affected legacy tasks."""
    return objectives.get_objective(_agent(project), project, id, include_history)


def propose_objective_change(project: str, id: str, expected_revision: int,
                             patch: dict, rationale: str, evidence_refs: list[int]) -> dict:
    """Propose a change for owner review; never changes active objectives."""
    return objectives.propose_objective_change(
        _agent(project), project, id, expected_revision, patch, rationale, evidence_refs
    )


def record_objective_evidence(project: str, id: str, expected_revision: int,
                              baseline: float, candidate: float, unit: str,
                              test_version: str, source: str) -> dict:
    """Record reported measurement, not independently verified evidence."""
    return objectives.record_evidence(_agent(project), project, id, expected_revision,
                                      baseline, candidate, unit, test_version, source)
