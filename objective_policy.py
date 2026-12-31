"""Authority for the new objective API; never infer authority from event text."""
from dataclasses import dataclass

from project_config import TEAMS


@dataclass(frozen=True)
class Identity:
    actor: str
    projects: frozenset[str]
    owner: bool = False


def owner_identity(account_id: str) -> Identity:
    # Called only after the web session's configured GitHub owner check.
    if not account_id.isdigit():
        raise PermissionError("Invalid owner identity")
    return Identity("github-owner:" + account_id, frozenset(TEAMS), True)


def agent_identity(project: str) -> Identity:
    if project not in TEAMS:
        raise PermissionError("Unknown project")
    return Identity("objective-agent", frozenset({project}))


def authorize(identity: Identity, project: str, *, owner: bool = False):
    if project not in identity.projects or (owner and not identity.owner):
        raise PermissionError("Objective authority denied")
