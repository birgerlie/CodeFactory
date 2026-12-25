"""One-user, one-build trials. Only the trusted build verifier may call arm.

The integrating server derives user_ref from the signed-in session and version
from its deployed build. Neither endpoint is meant for direct browser use.
"""

import time

from starlette.responses import JSONResponse
from starlette.routing import Route

import factory

WINDOW = 7 * 24 * 60 * 60


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pilot_trials (
        attempt INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id TEXT NOT NULL, project TEXT NOT NULL,
        feature TEXT NOT NULL, user_key TEXT NOT NULL, version TEXT NOT NULL,
        expires_at INTEGER NOT NULL, paused INTEGER NOT NULL DEFAULT 0,
        seen INTEGER NOT NULL DEFAULT 0,
        outcome TEXT CHECK(outcome IN ('better','same','worse')),
        UNIQUE(request_id,version)
    )""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS pilot_exclusive
        ON pilot_trials(project,feature) WHERE paused=0""")


def trial_status(trial, now):
    if trial["paused"]:
        return "paused"
    return "expired" if trial["expires_at"] <= now else "active"


def has_active_trial(db, project, feature):
    trial = db.execute(
        "SELECT * FROM pilot_trials WHERE project=? AND feature=? AND paused=0",
        (project, feature),
    ).fetchone()
    return trial is not None and trial_status(trial, time.time()) == "active"


def arm(db, request_id, project, feature, user_key, version):
    """Bind a verified build. Replayed deliveries cannot restart a trial."""
    factory.check(str(request_id), project, feature, user_key, version)
    if not request_id:
        raise ValueError("Missing request")
    init(db)
    # Serialize competing build callbacks before reading the binding.
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    old = db.execute(
        "SELECT * FROM pilot_trials WHERE request_id=? AND version=?",
        (request_id, version),
    ).fetchone()
    if old:
        if (old["project"], old["feature"], old["user_key"]) != (
            project,
            feature,
            user_key,
        ):
            raise ValueError("Existing pilot binding")
        return old["attempt"]
    db.execute(
        """UPDATE pilot_trials SET paused=1
        WHERE request_id=? OR (project=? AND feature=?)""",
        (request_id, project, feature),
    )
    return db.execute(
        """INSERT INTO pilot_trials
        (request_id,project,feature,user_key,version,expires_at)
        VALUES(?,?,?,?,?,?)""",
        (request_id, project, feature, user_key, version, int(time.time()) + WINDOW),
    ).lastrowid


def pause(db, request_id):
    init(db)
    db.execute("UPDATE pilot_trials SET paused=1 WHERE request_id=?", (request_id,))


def results(db, request_id):
    init(db)
    row = db.execute(
        """SELECT * FROM pilot_trials WHERE request_id=?
        ORDER BY attempt DESC LIMIT 1""",
        (request_id,),
    ).fetchone()
    if not row:
        return {
            "status": "off",
            "attempt": None,
            "version": None,
            "expires_at": None,
            "seen": False,
            "outcome": None,
        }
    state = trial_status(row, time.time())
    return {
        "status": state,
        "attempt": row["attempt"],
        "version": row["version"],
        "expires_at": row["expires_at"],
        "seen": bool(row["seen"]),
        "outcome": row["outcome"],
    }


def status(db, request_id):
    return results(db, request_id)["status"]


def reply(data, code=200):
    return JSONResponse(data, status_code=code, headers={"Cache-Control": "no-store"})


async def handle(request, feedback):
    import outreach

    deny = {"accepted": False} if feedback else {"enabled": False}
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body) > 16384:
            return reply(deny, 413)
    try:
        import json

        payload = json.loads(body)
        project, user, feature, version = (
            payload[k] for k in ("project", "user_ref", "feature", "version")
        )
        factory.check(project, user, feature, version)
        if feedback:
            attempt = payload["attempt"]
            outcome = payload["outcome"]
            if (
                type(attempt) is not int
                or not (0 < attempt < 2**63)
                or outcome not in ("better", "same", "worse")
            ):
                raise ValueError()
    except (ValueError, KeyError, TypeError, RecursionError):
        return reply(deny, 400)
    if outreach.authorized(request, project) is not True:
        return reply(deny, 403)
    try:
        key = outreach.user_key(project, user)
        factory.check(key)
    except (ValueError, KeyError):
        return reply(deny, 400)
    with factory.database() as db:
        init(db)
        db.execute("BEGIN IMMEDIATE")
        import requestflow

        requestflow.init(db)
        op = request.url.path.split("/")[-1]
        t = db.execute(
            "SELECT * FROM pilot_trials WHERE project=? AND feature=? AND version=? AND paused=0",
            (project, feature, version),
        ).fetchone()
        if (
            t
            and db.execute(
                "SELECT 1 FROM participants WHERE attempt=?", (t["attempt"],)
            ).fetchone()
        ):
            try:
                segment = outreach._digest(project, "segment", payload["cohort_ref"])
            except (KeyError, ValueError):
                return reply(deny)
            success = requestflow.gate(db, t, key, segment, op, payload)
            if op == "check":
                return reply(
                    {"enabled": True, "attempt": t["attempt"]} if success else deny
                )
            return reply({"accepted": success})
        if op == "used":
            return reply(deny)
        binding = (project, key, feature, version, int(time.time()))
        where = """ WHERE project=? AND user_key=? AND feature=? AND version=?
            AND paused=0 AND expires_at>?"""
        if feedback:
            updated = db.execute(
                "UPDATE pilot_trials SET outcome=?"
                + where
                + " AND attempt=? AND seen=1 AND outcome IS NULL",
                (outcome, *binding, attempt),
            )
            return reply({"accepted": updated.rowcount == 1})
        hit = db.execute(
            "UPDATE pilot_trials SET seen=1" + where + " RETURNING attempt", binding
        ).fetchone()
        return reply({"enabled": True, "attempt": hit[0]} if hit else deny)


async def check(request):
    return await handle(request, False)


async def feedback(request):
    return await handle(request, True)


routes = [
    Route("/pilot/used", check, methods=["POST"]),
    Route("/pilot/check", check, methods=["POST"]),
    Route("/pilot/feedback", feedback, methods=["POST"]),
]
