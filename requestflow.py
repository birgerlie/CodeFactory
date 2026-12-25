"""Feedback, independent assessments, assignments and owner decisions."""

import hmac
import json
import os
import re
import time
from html import escape as h

from starlette.responses import JSONResponse

import buildqueue
import dispatch
import factory as f
import learning
import pilotgate
from project_config import TEAMS

VIEW_PHASES = {
    "queued": "Venter på lokal agent",
    "review": "Tre uavhengige vurderinger",
    "coding": "Utvikling og separat kodegjennomgang",
    "ci": "Venter på GitHub CI",
    "held": "Trenger avklaring",
    "live": "Levert",
    "rejected": "Avvist",
}

STAGES = {
    "waiting": "Venter på produktteamet",
    "review": "Under vurdering",
    "ask": "Trenger din vurdering",
    "build": "Tildelt utvikling",
    "reject": "Avvist",
    "pilot": "Kun innsender",
    "peers": "Liten gruppe",
    "board": "Produktstyret",
    "all": "Åpnet for alle med vanlig tilgang",
    "paused": "Stanset",
}
N = 3


def init(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY,project TEXT,feature TEXT,body TEXT,source TEXT UNIQUE,user_key TEXT,segment TEXT, stage TEXT DEFAULT 'waiting', task TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS assessments(job INTEGER PRIMARY KEY,req INTEGER,role TEXT,vote TEXT,reason TEXT,UNIQUE(req,role))"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS participants(attempt INTEGER,user_key TEXT,used INTEGER DEFAULT 0,outcome TEXT,PRIMARY KEY(attempt,user_key))"""
    )
    if "acceptance" not in {
        row[1] for row in db.execute("PRAGMA table_info(assessments)")
    }:
        db.execute("ALTER TABLE assessments ADD COLUMN acceptance TEXT")
    if "expected_source" not in {
        row[1] for row in db.execute("PRAGMA table_info(requests)")
    }:
        db.execute("ALTER TABLE requests ADD COLUMN expected_source TEXT")
    pilotgate.init(db)


def notice(db, r, text, owner=False):
    f.record(
        db,
        r["project"],
        f"Produktstyret · #{r['id']} · {r['feature']}",
        "product",
        "birger" if owner else "all",
        "question" if owner else "standup",
        text,
    )


def get(db, i):
    r = db.execute("SELECT * FROM requests WHERE id=?", (i,)).fetchone()
    if not r:
        raise ValueError()
    return r


def move(db, r, stage, text):
    db.execute("UPDATE requests SET stage=? WHERE id=?", (stage, r["id"]))
    notice(db, r, text, stage in ("ask", "board"))


def submit(
    db, project, feature, text, source_id, user_key, segment=None, *, local=False
):
    init(db)
    text = re.sub(r"\S+@\S+|\b[\w-]{32,}\b", "[skjult]", text)
    cur = db.execute(
        "INSERT OR IGNORE INTO requests(project,feature,body,source,user_key,segment) VALUES(?,?,?,?,?,?)",
        (project, feature, text, source_id, user_key, segment),
    )
    if not cur.rowcount:
        return db.execute(
            "SELECT id FROM requests WHERE source=?", (source_id,)
        ).fetchone()[0]
    i = cur.lastrowid
    r = get(db, i)
    notice(db, r, "Nytt innspill til vurdering i /requests.")
    if not local:
        queue(db, r)
    return i


def queue(db, r, manual=False):
    if r["source"].startswith("auto:"):
        return False
    dispatch.init(db)
    if not db.execute(
        "SELECT 1 FROM runner WHERE seen>=datetime('now','-2 minutes')"
    ).fetchone():
        return False
    if not manual and (
        not db.execute("SELECT enabled FROM switches WHERE key='auto'").fetchone()[0]
        or db.execute(
            "SELECT count(*) FROM triggers WHERE date(created)=date('now')"
        ).fetchone()[0]
        > 2
    ):
        return False
    for role in ("feedback", "research", "product"):
        if not manual:
            db.execute(
                "INSERT INTO triggers(event) VALUES(?)", (f"fr:{r['id']}:{role}",)
            )
        job = db.execute(
            "INSERT INTO codex_jobs(project,mode,focus) VALUES(?,?,?)",
            (r["project"], role, f"Behov #{r['id']}"),
        ).lastrowid
        db.execute(
            "INSERT INTO assessments(job,req,role) VALUES(?,?,?)", (job, r["id"], role)
        )
    db.execute("UPDATE requests SET stage='review' WHERE id=?", (r["id"],))
    return True


def tick(db):
    init(db)
    for r in db.execute(
        """SELECT * FROM requests WHERE stage='review' AND id IN (SELECT req FROM assessments JOIN codex_jobs ON job=id WHERE state='utløpt')"""
    ).fetchall():
        move(db, r, "ask", "Vurdering utløpt. Vil du avvise eller sende til utvikling?")
    for r in db.execute(
        "SELECT * FROM requests WHERE stage='waiting' AND source NOT LIKE 'auto:%' ORDER BY id LIMIT 1"
    ):
        queue(db, r)


def context(job):
    with f.database() as db:
        init(db)
        r = db.execute(
            "SELECT * FROM requests JOIN assessments ON req=id WHERE job=?",
            (job["id"],),
        ).fetchone()
        if r:
            return {
                "feature_review": r["body"],
                "feature": r["feature"],
                "goal": TEAMS[r["project"]]["goal"],
            }


def build(db, request):
    criteria = [
        {
            "id": f"assessment:{row['job']}",
            "role": row["role"],
            "text": row["acceptance"] or row["reason"],
            "legacy": row["acceptance"] is None,
        }
        for row in db.execute(
            "SELECT * FROM assessments WHERE req=? AND vote='build' ORDER BY job",
            (request["id"],),
        )
    ]
    task = buildqueue.enqueue(
        db,
        request["id"],
        request["project"],
        request["feature"],
        request["body"][:1200],
        criteria=criteria,
        expected_source=request["expected_source"],
    )
    db.execute("UPDATE requests SET task=? WHERE id=?", (task, request["id"]))
    move(db, request, "build", f"{task} sendt til teamet. Venter på testet kandidat.")


def evaluate(db, job, body, ok):
    init(db)
    request = db.execute(
        "SELECT * FROM requests JOIN assessments ON req=id WHERE job=?", (job,)
    ).fetchone()
    if not request:
        return False
    try:
        assessment = json.loads(body)
        vote = assessment["decision"]
        f.check(assessment["reason"], assessment["acceptance"])
        if (
            not ok
            or vote not in ("build", "reject", "ask")
            or assessment["risk"] != "low"
        ):
            vote = "ask"
        reason = assessment["reason"][:270]
        acceptance = assessment["acceptance"]
    except (ValueError, TypeError, KeyError, RecursionError):
        vote, reason, acceptance = "ask", "Mangler gyldig vurdering.", None
    db.execute(
        "UPDATE assessments SET vote=?,reason=?,acceptance=? WHERE job=?",
        (vote, reason, acceptance, job),
    )
    votes = {
        x[0]
        for x in db.execute(
            "SELECT vote FROM assessments WHERE req=?", (request["id"],)
        )
    }
    if request["stage"] == "review" and None not in votes:
        if votes == {"build"}:
            build(db, request)
        elif votes == {"reject"}:
            move(
                db,
                request,
                "reject",
                "Tre av tre anbefaler avvisning. Ingen utvikling.",
            )
        else:
            move(
                db,
                request,
                "ask",
                "Usikkerhet, risiko eller uenighet. Vil du sende til utvikling?",
            )
    return True


def start_pilot(db, request, version, message):
    """Bind a verified candidate and its first participant in the caller's transaction."""
    if not db.in_transaction:
        raise RuntimeError("Pilot activation needs a write transaction")
    request_id = request["id"]
    request = get(db, request_id)
    if request["stage"] != "build" or not request["segment"]:
        raise ValueError("Bestillingen er ikke klar for pilot")
    project, feature = request["project"], request["feature"]
    if pilotgate.has_active_trial(db, project, feature):
        raise ValueError("Aktiv pilot")
    # Expiration must never replace a released version or reopen a closed attempt.
    if (
        db.execute(
            """SELECT 1 FROM pilot_trials t JOIN requests r ON t.request_id=r.id
        WHERE t.project=? AND t.feature=? AND t.paused=0 AND r.stage='all'""",
            (project, feature),
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM pilot_trials WHERE request_id=? AND version=?",
            (request_id, version),
        ).fetchone()
    ):
        raise ValueError("Eksisterende pilotbinding")
    attempt = pilotgate.arm(
        db, request_id, project, feature, request["user_key"], version
    )
    db.execute(
        "INSERT INTO participants(attempt,user_key) VALUES(?,?)",
        (attempt, request["user_key"]),
    )
    buildqueue.done(db, request_id)
    move(db, request, "pilot", message)
    return attempt


async def ready(req):
    import outreach

    try:
        payload = json.loads(await outreach._body(req))
        project = payload["project"]
        if project not in TEAMS:
            raise ValueError()
        key = os.getenv("CF_BUILD_KEY_" + project.split("/")[-1].upper(), "")
        if (
            len(key) < 32
            or not hmac.compare_digest(
                req.headers.get("authorization", "").encode(),
                ("Bearer " + key).encode(),
            )
            or outreach.authorized(req, project)
        ):
            return JSONResponse({}, 403)
        if (
            type(payload["request_id"]) is not int
            or not 0 < payload["request_id"] < 2**63
            or not re.fullmatch("[0-9a-f]{40}", payload["version"])
            or not all(
                payload[k] is True for k in ("ci", "review", "isolated", "rollback")
            )
        ):
            raise ValueError()
        with f.database() as db:
            db.execute("BEGIN IMMEDIATE")
            init(db)
            request = get(db, payload["request_id"])
            if (
                request["project"] != project
                or request["stage"] != "build"
                or request["feature"] != payload["feature"]
                or not request["segment"]
            ):
                raise ValueError()
            if (
                request["source"].startswith("auto:")
                and not db.execute(
                    "SELECT 1 FROM auto_views WHERE id=? AND phase='held'",
                    (request["id"],),
                ).fetchone()
            ):
                raise ValueError("Automatisk kandidat krever egen CI-kontroll")
            attempt = start_pilot(
                db, request, payload["version"], "Kandidat klar for innsender alene."
            )
        return JSONResponse({"attempt": attempt})
    except (ValueError, KeyError, TypeError, RecursionError):
        return JSONResponse({}, 400)


def gate(db, trial, key, segment, op, payload):
    request = get(db, trial["request_id"])
    if request["stage"] == "all":
        return op == "check"
    if (
        pilotgate.trial_status(trial, time.time()) != "active"
        or segment != request["segment"]
        or request["stage"] not in ("pilot", "peers", "board")
    ):
        return False
    pair = (trial["attempt"], key)
    member = db.execute(
        "SELECT * FROM participants WHERE attempt=? AND user_key=?", pair
    ).fetchone()
    if op == "check":
        if member:
            return True
        if (
            request["stage"] != "peers"
            or db.execute(
                "SELECT count(*) FROM participants WHERE attempt=?", (trial["attempt"],)
            ).fetchone()[0]
            >= N + 1
        ):
            return False
        db.execute("INSERT INTO participants(attempt,user_key) VALUES(?,?)", pair)
        return True
    if (
        not member
        or payload.get("attempt") != trial["attempt"]
        or type(payload.get("attempt")) is not int
    ):
        return False
    if op == "used":
        db.execute(
            "UPDATE participants SET used=1 WHERE attempt=? AND user_key=?", pair
        )
        return True
    if not member["used"] or member["outcome"]:
        return False
    outcome = payload["outcome"]
    db.execute(
        "UPDATE participants SET outcome=? WHERE attempt=? AND user_key=?",
        (outcome, *pair),
    )
    if outcome != "better":
        pilotgate.pause(db, request["id"])
        move(
            db,
            request,
            "paused",
            "Piloten stoppet. En deltaker svarte "
            + ("verre" if outcome == "worse" else "uendret")
            + ".",
        )
    elif key == request["user_key"]:
        db.execute(
            "UPDATE pilot_trials SET expires_at=? WHERE attempt=?",
            (int(time.time()) + pilotgate.WINDOW, trial["attempt"]),
        )
        move(
            db,
            request,
            "peers",
            f"Innsender bekreftet bedring etter bruk. Åpnet for inntil {N} med samme profil.",
        )
    elif (
        db.execute(
            "SELECT count(*) FROM participants WHERE attempt=? AND outcome='better'",
            (trial["attempt"],),
        ).fetchone()[0]
        == N + 1
    ):
        move(
            db,
            request,
            "board",
            f"Innsender og {N}/{N} i gruppen opplevde bedring. Lite utvalg. Skal denne versjonen åpnes for alle med tilgang?",
        )
    return True


def change(form):
    with f.database() as db:
        db.execute("BEGIN IMMEDIATE")
        init(db)
        r = get(db, int(form["id"]))
        action = form["action"]
        s = r["stage"]
        if action == "review" and s == "waiting":
            if not queue(db, r, True):
                raise ValueError()
        elif action == "build" and s == "ask":
            build(db, r)
        elif action == "reject" and s == "ask":
            move(db, r, "reject", "Avvist av eier.")
        elif action == "pause" and s in ("pilot", "peers", "board", "all"):
            pilotgate.pause(db, r["id"])
            move(db, r, "paused", "Eier stanset utrullingen.")
        elif (
            action == "release"
            and s == "board"
            and pilotgate.status(db, r["id"]) == "active"
        ):
            t = pilotgate.results(db, r["id"])
            if (
                t["version"] != form["version"]
                or db.execute(
                    "SELECT count(*) FROM participants WHERE attempt=? AND used=1 AND outcome='better'",
                    (t["attempt"],),
                ).fetchone()[0]
                != N + 1
            ):
                raise ValueError()
            move(db, r, "all", "Eier godkjente bred tilgang til " + t["version"])
        else:
            raise ValueError()
        f.record(
            db,
            r["project"],
            f"Produktstyret · #{r['id']} · {r['feature']}",
            "birger",
            "all",
            "decision",
            action + " " + form.get("version", "")[:40],
        )


def page(csrf, only=None, embedded=False):
    out = [
        learning.STYLE,
        '<nav><a href="/">Oversikt</a><a href="/learn">Forsøk</a><a href="/forum">Teamforum</a></nav><h1>Produktstyret</h1><p>Innsender først → tre med samme rolle eller profil → din beslutning. Bare «bedre» etter bruk teller. Uten fullt svar innen sju dager stenger testen.</p>',
    ]
    with f.database() as db:
        init(db)
        dispatch.init(db)
        online = db.execute(
            "SELECT 1 FROM runner WHERE seen>=datetime('now','-2 minutes')"
        ).fetchone()
        if not online:
            out.append(
                "<p>Agentene venter på innlogging eller API-tilgang. Innspill lagres i køen.</p>"
            )
        rows = db.execute(
            "SELECT * FROM requests ORDER BY stage IN ('board','ask') DESC,id DESC"
        ).fetchall()
        if not rows:
            out.append(
                "<section>Ingen innspill ennå. Etter at du fullfører en tavleoppgave, kan du foreslå en forbedring.</section>"
            )
        if embedded:
            out = []
        for r in rows:
            i = r["id"]
            if only is not None and i != only:
                continue
            s = r["stage"]
            t = pilotgate.results(db, i)
            expired = t["status"] == "expired" and s != "all"
            label = "Utløpt · ingen utvidelse" if expired else STAGES[s]
            out.append(
                f"""<section id="request-{i}"><small>#{i} · {h(r["project"])} · {r["created"]} UTC</small><h2>{h(r["feature"])}</h2><b>{label}</b><p>{h(r["body"])}</p>"""
            )
            if r["expected_source"]:
                out.append(f"<p>Valgt datakilde · {h(r['expected_source'])}</p>")
            if r["source"].startswith("auto:"):
                v = db.execute("SELECT * FROM auto_views WHERE id=?", (i,)).fetchone()
                if v:
                    out.append(
                        "<p>"
                        + VIEW_PHASES[v["phase"]]
                        + " · "
                        + h(v["reason"] or "")
                        + "</p>"
                    )
                    if v["sha"]:
                        out.append(
                            f'<a href="https://github.com/birgerlie/CodeFactory/commit/{v["sha"]}">Se kode</a> · <a href="/#autodev">Til visningen</a>'
                        )
            if not r["segment"]:
                out.append("<p>Mangler profil for pilot.</p>")
            for v in db.execute("SELECT * FROM assessments WHERE req=?", (i,)):
                out.append(
                    f"<p>{v['role']} · {v['vote'] or 'venter'} · {h(v['reason'] or '')}</p>"
                )
                if v["acceptance"]:
                    out.append(f"<p>Akseptansekriterium · {h(v['acceptance'])}</p>")
            version = t["version"] or ""
            if t["attempt"]:
                n, used, better = db.execute(
                    "SELECT count(*),sum(used),sum(outcome='better') FROM participants WHERE attempt=?",
                    (t["attempt"],),
                ).fetchone()
                out.append(
                    f"<p>Versjon {h(version[:12])} · {n} valgt · {used} brukt · {better or 0} svarte bedre</p>"
                )
            if s == "board" and not expired:
                out.append(
                    "<p>Vurder utvalget, risiko for andre roller og mulighet for tilbakeføring før du åpner for alle.</p>"
                )
            actions = {
                "waiting": [("review", "Be om vurdering")]
                if online and not r["source"].startswith("auto:")
                else [],
                "ask": [("build", "Send til utvikling"), ("reject", "Avvis")],
                "board": [] if expired else [("release", "Åpne for alle med tilgang")],
            }.get(s, [])
            if s in ("pilot", "peers", "board", "all"):
                actions.append(("pause", "Stans"))
            if actions:
                out.append(
                    f'<form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}"><input type="hidden" name="kind" value="request"><input type="hidden" name="id" value="{i}"><input type="hidden" name="version" value="{h(version)}">'
                    + "".join(
                        f'<button name="action" value="{k}">{v}</button>'
                        for k, v in actions
                    )
                    + "</form>"
                )
            out.append("</section>")
    return "".join(out)


def attention():
    with f.database() as db:
        init(db)
        n = db.execute(
            """SELECT count(*) FROM requests WHERE stage='ask' OR (stage='board' AND EXISTS (SELECT 1 FROM pilot_trials WHERE request_id=requests.id AND paused=0 AND expires_at>?))""",
            (int(time.time()),),
        ).fetchone()[0]
        return f" · {n} til beslutning" if n else ""
