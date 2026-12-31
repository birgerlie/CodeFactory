"""Versioned objectives in the existing SQLite event graph.

Only owner-authorized calls create active objectives or append revisions.
Proposals and evidence are claims, not execution mandates.
"""
import json

import factory as f
from objective_policy import agent_identity, authorize, owner_identity

STATES = {"active", "paused", "achieved", "superseded", "cancelled"}
FIELDS = {"title", "outcome", "metric", "constraints", "parent_id", "why", "priority", "status"}


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _current(db, project, node):
    row = db.execute("""
        SELECT o.id, r.revision, r.body FROM objectives o
        JOIN objective_revisions r ON r.objective_id=o.id
        WHERE o.project=? AND o.id=? ORDER BY r.revision DESC LIMIT 1
        """, (project, node)).fetchone()
    if row is None:
        raise ValueError("Unknown objective in project")
    return {"id": row["id"], "revision": row["revision"], **json.loads(row["body"])}


def _all(db, project):
    return [_current(db, project, r[0]) for r in db.execute(
        "SELECT id FROM objectives WHERE project=? ORDER BY created_event", (project,)
    )]


def _validate(db, project, node, body):
    if set(body) != FIELDS:
        raise ValueError("Invalid objective fields")
    f.check(body["title"], body["outcome"], body["metric"], body["why"])
    if (not isinstance(body["constraints"], list)
            or len(body["constraints"]) > 50
            or type(body["priority"]) is not int
            or not 1 <= body["priority"] <= 5
            or body["status"] not in STATES):
        raise ValueError("Invalid objective metadata")
    f.check(*body["constraints"])
    parent = body["parent_id"]
    if parent is None:
        if any(x["id"] != node and x["parent_id"] is None for x in _all(db, project)):
            raise ValueError("Project already has a root objective")
    else:
        seen = {node}
        while parent is not None:
            if not isinstance(parent, str) or parent in seen:
                raise ValueError("Objective tree cycle")
            seen.add(parent)
            parent = _current(db, project, parent)["parent_id"]


def _impact(db, project, node):
    affected = {node}
    items = _all(db, project)
    while True:
        more = {x["id"] for x in items if x["parent_id"] in affected} - affected
        if not more:
            break
        affected.update(more)
    rows = db.execute("""
        SELECT subject, relation, object FROM edges JOIN events ON event=id
        WHERE project=? AND relation IN ('contributesTo','dependsOn')
        """, (project,)).fetchall()
    tasks = {r["subject"] for r in rows
             if r["relation"] == "contributesTo" and r["object"] in affected}
    while True:
        more = {r["subject"] for r in rows if r["relation"] == "dependsOn"
                and r["object"] in tasks} - tasks
        if not more:
            break
        tasks.update(more)
    return {"objectives": sorted(affected), "tasks": sorted(tasks),
            "action": "review_required", "execution_changed": False}


def _revision(db, project, node, number, body, actor, reason):
    event = f.record(db, project, node, actor, "all", "objective_revision", reason)
    db.execute("INSERT INTO objective_revisions VALUES(?,?,?,?)",
               (node, number, event, encode(body)))
    f.edge(db, event, node, "improves", "outcome:" + body["outcome"])
    f.edge(db, event, node, "measuredBy", f"metric:{node}:{number} " + body["metric"])


def create_objective(identity, project, title, outcome, metric, constraints,
                     idempotency_key, parent_id=None, why="", priority=3):
    authorize(identity, project, owner=True)
    f.check(idempotency_key)
    body = dict(title=title, outcome=outcome, metric=metric, constraints=constraints,
                parent_id=parent_id, why=why, priority=priority, status="active")
    with f.database() as db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT id, request_body FROM objectives WHERE project=? AND request_key=?",
                         (project, idempotency_key)).fetchone()
        if old:
            if old["request_body"] != encode(body):
                raise ValueError("Idempotency key already used for different objective")
            return _current(db, project, old["id"])
        _validate(db, project, None, body)
        event = f.record(db, project, title, identity.actor, "all", "objective_created", why)
        node = f"goal:{event}"
        db.execute("INSERT INTO objectives VALUES(?,?,?,?,?)",
                   (node, project, event, idempotency_key, encode(body)))
        _revision(db, project, node, 1, body, identity.actor, why)
        return _current(db, project, node)


def list_objectives(identity, project, status=None, after=0, limit=100):
    authorize(identity, project)
    if status is not None and status not in STATES:
        raise ValueError("Invalid objective status")
    if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid pagination")
    with f.database() as db:
        return [x for x in _all(db, project)
                if int(x["id"].split(":")[1]) > after
                and (status is None or x["status"] == status)][:limit]


def get_objective(identity, project, node, include_history=False):
    authorize(identity, project)
    with f.database() as db:
        result = _current(db, project, node)
        result["impact"] = _impact(db, project, node)
        result["evidence"] = [
            {"id": r["id"], "created": r["created"], "source": r["source"],
             **json.loads(r["body"])}
            for r in db.execute("SELECT id, created, source, body FROM events WHERE project=? AND topic=? AND kind='objective_evidence' ORDER BY id", (project, node))
        ]
        result["proposals"] = [
            dict(id=r["id"], expected_revision=r["expected_revision"],
                 patch=json.loads(r["patch"]), evidence=json.loads(r["evidence"]),
                 impact=json.loads(r["impact"]), rationale=r["body"], actor=r["actor"],
                 decision=r["decision"], decision_reason=r["decision_reason"])
            for r in db.execute("""
            SELECT p.*, e.body, e.actor, d.decision, de.body AS decision_reason
            FROM objective_proposals p JOIN events e ON e.id=p.id
            LEFT JOIN objective_decisions d ON d.proposal_id=p.id
            LEFT JOIN events de ON de.id=d.event
            WHERE p.objective_id=? ORDER BY p.id
            """, (node,))
        ]
        if include_history:
            result["history"] = [
                dict(revision=r["revision"], actor=r["actor"], reason=r["reason"],
                     created=r["created"], **json.loads(r["body"]))
                for r in db.execute("""
                SELECT r.*, e.actor, e.body AS reason, e.created
                FROM objective_revisions r JOIN events e ON e.id=r.event
                WHERE objective_id=? ORDER BY revision
                """, (node,))
            ]
        return result


def _candidate(db, project, node, expected_revision, patch):
    current = _current(db, project, node)
    if type(expected_revision) is not int or current["revision"] != expected_revision:
        raise ValueError("Objective revision conflict")
    if not isinstance(patch, dict) or not patch or not set(patch) <= FIELDS:
        raise ValueError("Invalid objective patch")
    body = {k: current[k] for k in FIELDS}
    body.update(patch)
    _validate(db, project, node, body)
    return body


def _evidence(db, project, refs):
    if not isinstance(refs, list) or len(refs) > 50:
        raise ValueError("Invalid evidence refs")
    result = []
    for ref in refs:
        if type(ref) is not int:
            raise ValueError("Evidence refs must be event IDs")
        row = db.execute(
            "SELECT id, kind, source, created, body, topic FROM events WHERE project=? AND id=?",
            (project, ref)).fetchone()
        if not row or row["kind"] not in {"claim", "feedback", "objective_evidence"}:
            raise ValueError("Unknown evidence in project")
        result.append({**dict(row), "verification": "reported"})
    return result


def propose_objective_change(identity, project, node, expected_revision,
                             patch, rationale, evidence_refs):
    authorize(identity, project)
    f.check(rationale)
    with f.database() as db:
        db.execute("BEGIN IMMEDIATE")
        _candidate(db, project, node, expected_revision, patch)
        evidence = _evidence(db, project, evidence_refs)
        impact = _impact(db, project, node)
        event = f.record(db, project, node, identity.actor, "owner",
                         "objective_proposal", rationale)
        db.execute("INSERT INTO objective_proposals VALUES(?,?,?,?,?,?)",
                   (event, node, expected_revision, encode(patch), encode(evidence), encode(impact)))
        return {"id": event, "expected_revision": expected_revision, "impact": impact}


def decide_objective_change(identity, project, proposal_id, expected_revision,
                            decision, rationale):
    authorize(identity, project, owner=True)
    f.check(rationale)
    if decision not in {"approve", "reject"}:
        raise ValueError("Invalid decision")
    with f.database() as db:
        db.execute("BEGIN IMMEDIATE")
        proposal = db.execute("""
            SELECT p.* FROM objective_proposals p JOIN objectives o ON o.id=p.objective_id
            WHERE p.id=? AND o.project=? AND NOT EXISTS
                (SELECT 1 FROM objective_decisions d WHERE d.proposal_id=p.id)
            """, (proposal_id, project)).fetchone()
        if not proposal or proposal["expected_revision"] != expected_revision:
            raise ValueError("Unknown, decided or stale proposal")
        node = proposal["objective_id"]
        current = _current(db, project, node)
        impact = _impact(db, project, node)
        if decision == "approve":
            if current["revision"] != expected_revision:
                raise ValueError("Objective revision conflict")
            if impact != json.loads(proposal["impact"]):
                raise ValueError("Objective impact changed; submit a fresh proposal")
            body = _candidate(db, project, node, expected_revision, json.loads(proposal["patch"]))
            _revision(db, project, node, expected_revision + 1, body, identity.actor, rationale)
        event = f.record(db, project, node, identity.actor, "all", "objective_decision", rationale)
        db.execute("INSERT INTO objective_decisions VALUES(?,?,?,?)",
                   (proposal_id, event, decision, encode(impact)))
        return {**_current(db, project, node), "decision": decision, "impact": impact}


def record_evidence(identity, project, node, expected_revision, baseline, candidate,
                    unit, test_version, source):
    """Append a measurement linked to the exact objective revision."""
    import math

    authorize(identity, project)
    f.check(unit, test_version, source)
    if any(type(x) not in (int, float) or not math.isfinite(x)
           for x in (baseline, candidate)):
        raise ValueError("Invalid evidence measurement")
    with f.database() as db:
        db.execute("BEGIN IMMEDIATE")
        current = _current(db, project, node)
        if type(expected_revision) is not int or expected_revision != current["revision"]:
            raise ValueError("Objective revision conflict")
        body = {"revision": expected_revision, "baseline": baseline,
                "candidate": candidate, "unit": unit, "test_version": test_version,
                "verification": "reported"}
        event = f.record(db, project, node, identity.actor, "all", "objective_evidence",
                         encode(body), source)
        return {"id": event, **body, "source": source}
