"""Opt-in CodeFactory feedback jobs. Local generation, branch CI, owner-only trial."""

import json
import os
import re
import secrets
import time
from html import escape as h

import httpx
import jwt
from starlette.responses import JSONResponse

import board
import buildqueue
import delivery
import dispatch
import factory as f
import pilotgate
import requestflow as flow
import viewspec
from project_config import TEAMS

ROLES = ("feedback", "research", "product")
FEATURE = "dashboard-view"
PHASES = flow.VIEW_PHASES


def init(db):
    flow.init(db)
    db.execute(
        """CREATE TABLE IF NOT EXISTS auto_views(id INTEGER PRIMARY KEY,phase TEXT,token TEXT,expires INTEGER,source TEXT,sha TEXT,base TEXT,reason TEXT,run TEXT)"""
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS dev_status(id INTEGER PRIMARY KEY,seen INTEGER)"
    )


def submit(db, text, nonce, expected_source):
    if expected_source not in viewspec.SOURCES:
        raise ValueError("Velg datakilde")
    f.check(text)
    if len(text) > 600 or not re.fullmatch("[a-f0-9]{32}", nonce):
        raise ValueError()
    init(db)
    if db.execute(
        "SELECT 1 FROM auto_views WHERE phase IN ('queued','review','coding','ci')"
    ).fetchone():
        raise ValueError("Én bestilling om gangen")
    if pilotgate.has_active_trial(db, delivery.PROJECT, FEATURE):
        raise ValueError("Aktiv pilot")
    request_id = flow.submit(
        db,
        delivery.PROJECT,
        FEATURE,
        text,
        "auto:" + nonce,
        *delivery.identity(),
        local=True,
    )
    db.execute(
        "UPDATE requests SET expected_source=? WHERE id=? AND expected_source IS NULL",
        (expected_source, request_id),
    )
    db.execute(
        "INSERT OR IGNORE INTO auto_views(id,phase) VALUES(?,'queued')", (request_id,)
    )
    return request_id


def hold(db, request_id, why):
    request = flow.get(db, request_id)
    db.execute(
        "UPDATE auto_views SET phase='held',token=NULL,reason=? WHERE id=?",
        (why, request_id),
    )
    if request["stage"] == "build":
        buildqueue.done(db, request_id)
    flow.move(db, request, "ask", why + " Vurder manuell utvikling eller avvisning.")


def expire(db):
    # Orders created before source selection need a new explicit choice.
    for row in db.execute(
        """SELECT a.id FROM auto_views a JOIN requests r ON a.id=r.id
        WHERE a.phase IN ('queued','review','coding','ci') AND r.expected_source IS NULL"""
    ).fetchall():
        hold(db, row["id"], "Mangler valgt datakilde. Bestill visningen på nytt.")
    for x in db.execute(
        "SELECT id FROM auto_views WHERE phase IN ('review','coding','ci') AND expires<=?",
        (int(time.time()),),
    ).fetchall():
        hold(db, x[0], "Utvikling eller CI overskred tidsgrensen.")


def claim(db):
    init(db)
    dispatch.init(db)
    expire(db)
    now = int(time.time())
    db.execute("INSERT OR REPLACE INTO dev_status VALUES(1,?)", (now,))
    request = db.execute(
        "SELECT r.* FROM requests r JOIN auto_views a ON a.id=r.id WHERE a.phase='queued' AND r.stage='waiting' ORDER BY r.id LIMIT 1"
    ).fetchone()
    if (
        not request
        or db.execute(
            "SELECT count(*) FROM triggers WHERE date(created)=date('now')"
        ).fetchone()[0]
    ):
        return {}
    token = secrets.token_hex(24)
    for n in range(5):
        db.execute(
            "INSERT INTO triggers(event) VALUES(?)", (f"dev:{request['id']}:{n}",)
        )
    db.execute(
        "UPDATE auto_views SET phase='review',token=?,expires=? WHERE id=?",
        (token, now + 1800, request["id"]),
    )
    db.execute("UPDATE requests SET stage='review' WHERE id=?", (request["id"],))
    return {
        "id": request["id"],
        "token": token,
        "body": request["body"],
        "expected_source": request["expected_source"],
        "base": os.environ["RAILWAY_GIT_COMMIT_SHA"],
    }


def update(db, payload):
    init(db)
    expire(db)
    request_id = payload["id"]
    candidate = db.execute(
        "SELECT * FROM auto_views WHERE id=? AND token=? AND phase IN ('review','coding','ci')",
        (request_id, payload["token"]),
    ).fetchone()
    if not candidate:
        raise ValueError()
    if payload["op"] == "fail":
        hold(db, request_id, "Agenten stoppet. " + payload.get("why", "")[:250])
        return {}
    if candidate["phase"] == "review" and payload["op"] == "votes":
        for role in ROLES:
            job_id = db.execute(
                "INSERT INTO codex_jobs(project,mode,focus,state,used,result) VALUES(?,?,?,'ferdig','ChatGPT',?)",
                (
                    delivery.PROJECT,
                    role,
                    f"Lokal vurdering #{request_id}",
                    payload["votes"][role][:2000],
                ),
            ).lastrowid
            db.execute(
                "INSERT INTO assessments(job,req,role) VALUES(?,?,?)",
                (job_id, request_id, role),
            )
        for row in db.execute(
            "SELECT job,role FROM assessments WHERE req=?", (request_id,)
        ).fetchall():
            flow.evaluate(db, row["job"], payload["votes"][row["role"]], True)
        stage = flow.get(db, request_id)["stage"]
        phase = {"build": "coding", "reject": "rejected", "ask": "held"}[stage]
        db.execute(
            "UPDATE auto_views SET phase=?,token=? WHERE id=?",
            (phase, payload["token"] if phase == "coding" else None, request_id),
        )
        return {"build": phase == "coding"}
    if candidate["phase"] == "coding" and payload["op"] == "candidate":
        if (
            payload["base"] != os.getenv("RAILWAY_GIT_COMMIT_SHA")
            or not re.fullmatch("[a-f0-9]{40}", payload["sha"])
            or payload["review"]["approve"] is not True
        ):
            raise ValueError()
        viewspec.validate_for(
            payload["source"], flow.get(db, request_id)["expected_source"]
        )
        reason = payload["review"]["reason"]
        f.check(reason)
        db.execute(
            "UPDATE auto_views SET phase='ci',source=?,sha=?,base=?,reason=? WHERE id=?",
            (
                payload["source"],
                payload["sha"],
                payload["base"],
                reason[:300],
                request_id,
            ),
        )
        flow.notice(
            db,
            flow.get(db, request_id),
            "Uavhengig gjennomgang godkjent. " + reason[:300] + " Venter på CI.",
        )
        return {"branch": f"cf-pilot/{request_id}"}
    raise ValueError()


def activate(db, claims, source):
    init(db)
    request_id = int(claims["ref"].split("/")[-1])
    candidate = db.execute(
        "SELECT * FROM auto_views WHERE id=? AND sha=? AND source=?",
        (request_id, claims["sha"], source),
    ).fetchone()
    if not candidate or candidate["base"] != os.getenv("RAILWAY_GIT_COMMIT_SHA"):
        raise ValueError()
    if candidate["phase"] == "live":
        return
    if candidate["phase"] != "ci" or candidate["expires"] <= time.time():
        raise ValueError()
    request = flow.get(db, request_id)
    if (
        request["project"],
        request["feature"],
        request["user_key"],
        request["segment"],
        request["stage"],
    ) != (
        delivery.PROJECT,
        FEATURE,
        *delivery.identity(),
        "build",
    ):
        raise ValueError()
    viewspec.validate_for(source, request["expected_source"])
    flow.start_pilot(
        db,
        request,
        candidate["sha"],
        f"Ny visning levert til innsender. https://github.com/{delivery.PROJECT}/actions/runs/{claims['run_id']}",
    )
    db.execute(
        "UPDATE auto_views SET phase='live',run=?,token=NULL WHERE id=?",
        (claims["run_id"], request_id),
    )


async def endpoint(req):
    try:
        buf = bytearray()
        async for chunk in req.stream():
            buf.extend(chunk)
            if len(buf) > 32000:
                raise ValueError()
        auth = req.headers.get("authorization", "")
        if req.url.path == "/develop/ci":
            if not auth.startswith("Bearer ") or len(auth) > 12000:
                raise ValueError()
            token = auth[7:]
            data = jwt.decode(token, options={"verify_signature": False})
            ref = data["ref"]
            if not re.fullmatch("refs/heads/cf-pilot/[1-9][0-9]{0,12}", ref):
                raise ValueError()
            async with httpx.AsyncClient(timeout=5) as client:
                keys = (
                    (await client.get(delivery.ISS + "/.well-known/jwks"))
                    .raise_for_status()
                    .json()["keys"]
                )
            claims = delivery.verify(
                token,
                keys,
                ref=ref,
                audience=delivery.AUD.replace("/pilot/deploy", "/develop/ci"),
            )
            with f.database() as db:
                db.execute("BEGIN IMMEDIATE")
                activate(db, claims, buf.decode())
            return JSONResponse({"ok": True})
        key = os.environ.get("CF_DEV_KEY", "")
        if len(key) < 32 or not secrets.compare_digest(
            auth.encode(), ("Bearer " + key).encode()
        ):
            raise ValueError()
        data = json.loads(buf)
        with f.database() as db:
            db.execute("BEGIN IMMEDIATE")
            return JSONResponse(
                claim(db) if data["op"] == "claim" else update(db, data)
            )
    except (
        ValueError,
        TypeError,
        KeyError,
        StopIteration,
        AttributeError,
        jwt.PyJWTError,
        RecursionError,
    ):
        return JSONResponse({}, 403)


def groups(db, source):
    rows = {}

    def add(p, title, status, step, url):
        rows.setdefault(p.split("/")[-1], []).append(
            {"title": title, "status": status, "next": step, "url": url}
        )

    if source == "standup":
        for e in board.board():
            for s in e["steps"]:
                if board.is_open(s):
                    add(
                        e["project"],
                        s["detail"],
                        "Mottatt" if s["received"] else "Venter på mottak",
                        s["role"],
                        f"/forum?event={e['id']}#standup-{e['id']}",
                    )
    elif source == "pilots":
        for r in db.execute(
            "SELECT * FROM requests WHERE stage IN ('pilot','peers','board')"
        ):
            if pilotgate.status(db, r["id"]) == "active":
                add(
                    r["project"],
                    {
                        "decision-inbox": "Beslutningslisten",
                        "dashboard-view": "Automatisk oversikt",
                    }.get(r["feature"], r["feature"]),
                    flow.STAGES[r["stage"]],
                    {
                        "pilot": "Prøv og gi svar",
                        "peers": "Vent på gruppen",
                        "board": "Ta stilling til utrulling",
                    }[r["stage"]],
                    f"/requests#request-{r['id']}",
                )
    elif source == "ci":
        import portfolio

        for p, r in portfolio.portfolio().items():
            if p in TEAMS and (r.get("ci") or {}).get("state") == "Feil":
                add(
                    p,
                    p.split("/")[-1],
                    "Feil",
                    "Se sjekker",
                    f"https://github.com/{p}/actions",
                )
    return rows


def live(db):
    trial = db.execute(
        """SELECT t.*,a.source,p.used,p.outcome AS answer FROM auto_views a JOIN pilot_trials t ON a.sha=t.version AND t.request_id=a.id JOIN participants p ON p.attempt=t.attempt AND p.user_key=t.user_key WHERE t.project=? AND t.feature=? AND t.user_key=? AND t.paused=0 AND a.phase='live'""",
        (delivery.PROJECT, FEATURE, delivery.identity()[0]),
    ).fetchone()
    if trial and pilotgate.trial_status(trial, time.time()) == "active":
        return trial


def action(form):
    with f.database() as db:
        db.execute("BEGIN IMMEDIATE")
        init(db)
        expire(db)
        if form["action"] == "submit":
            return "/requests#request-" + str(
                submit(
                    db, form["body"].strip(), form["nonce"], form.get("expected_source")
                )
            )
        t = live(db)
        if not t or form["attempt"] != str(t["attempt"]):
            raise ValueError()
        payload = {"attempt": t["attempt"]}
        if form["action"] == "open":
            if not flow.gate(db, t, *delivery.identity(), "used", payload):
                raise ValueError()
        else:
            if form["action"] not in ("better", "same", "worse") or not flow.gate(
                db,
                t,
                *delivery.identity(),
                "feedback",
                payload | {"outcome": form["action"]},
            ):
                raise ValueError()
            f.record(
                db,
                delivery.PROJECT,
                "Pilot #" + t["request_id"],
                "pilot",
                "all",
                "retro",
                "Innsender vurderte visningen som "
                + {"better": "bedre", "same": "uendret", "worse": "verre"}[
                    form["action"]
                ]
                + ".",
            )
            return "/requests#request-" + t["request_id"]
    return "/#autodev"


def panel(csrf):
    prefix = f'<form action="/owner" method="post"><input type="hidden" name="kind" value="develop"><input type="hidden" name="csrf" value="{h(csrf)}">'
    with f.database() as db:
        init(db)
        expire(db)
        t = live(db)
        out = ['<section id="autodev"><b>Utviklingspilot · CodeFactory</b>']
        if t:
            out.append(
                prefix + f'<input type="hidden" name="attempt" value="{t["attempt"]}">'
            )
            if not t["used"]:
                out.append(
                    '<p>Din nye visning er klar.</p><button name="action" value="open">Prøv visningen</button>'
                )
            else:
                out.append(
                    viewspec.render(
                        t["source"],
                        groups(db, viewspec.parse(t["source"]).get("source")),
                    )
                )
                if not t["answer"]:
                    out.append(
                        '<p>Ble oppgaven enklere?</p><button name="action" value="better">Bedre</button> <button name="action" value="same">Uendret</button> <button name="action" value="worse">Verre</button>'
                    )
                else:
                    out.append("<p>Takk for svaret.</p>")
            out.append("</form>")
        else:
            v = db.execute(
                "SELECT * FROM auto_views WHERE phase IN ('queued','review','coding','ci')"
            ).fetchone()
            if v:
                out.append(f"<p>#{v['id']} · {PHASES[v['phase']]}</p>")
            else:
                out.append(
                    f'<details><summary>Foreslå en ny oversikt</summary>{prefix}<input type="hidden" name="nonce" value="{secrets.token_hex(16)}"><label>Datakilde <select name="expected_source" required><option value="">Velg datakilde</option><option value="standup">Åpne standupoppgaver</option><option value="pilots">Aktive piloter</option><option value="ci">Røde CI-sjekker</option></select></label><p>Unngå persondata og hemmeligheter. Sender behovet til Codex for vurdering og automatisk utvikling.</p><textarea required maxlength="600" aria-label="Behov" name="body"></textarea><button name="action" value="submit">Vurder og bygg</button></form></details>'
                )
        online = db.execute(
            "SELECT 1 FROM dev_status WHERE seen>?", (time.time() - 300,)
        ).fetchone()
        out.append(
            "<small>"
            + ("Lokal agent tilkoblet" if online else "Venter på lokal agent")
            + ' · Inntil én ny visning per UTC-døgn · <a href="/requests">Følg sakene</a></small></section>'
        )
        return "".join(out)
