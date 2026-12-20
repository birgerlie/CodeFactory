"""Owner jobs and bounded GitHub triggers. No shell commands or free-form prompts over the wire."""

import os
import secrets
from html import escape

import board
import build_roles
import factory as f
import teams

MODES = {
    k: next(x[2:] for x in card.splitlines()[1:] if x.startswith("# "))
    for k, card in build_roles.bundle().items()
}


def init(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS triggers (event TEXT PRIMARY KEY,created TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS switches (key TEXT PRIMARY KEY,enabled INTEGER)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS runner_status (id INTEGER PRIMARY KEY,seen TEXT)"
    )
    db.execute("""CREATE TABLE IF NOT EXISTS codex_jobs(
        id INTEGER PRIMARY KEY, project TEXT NOT NULL, mode TEXT NOT NULL,
        created TEXT DEFAULT CURRENT_TIMESTAMP, started TEXT, ticket TEXT, focus TEXT,
        state TEXT DEFAULT 'venter', result TEXT)""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(codex_jobs)")}
    for key, definition in [
        ("preference", "TEXT DEFAULT 'auto'"),
        ("used", "TEXT"),
        ("discussion", "TEXT"),
    ]:
        if key not in columns:
            db.execute(f"ALTER TABLE codex_jobs ADD COLUMN {key} {definition}")
    db.execute("INSERT OR IGNORE INTO switches VALUES ('auto',0)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS capabilities (id INTEGER PRIMARY KEY,chat INTEGER,api INTEGER,seen TEXT)"
    )
    db.execute("""UPDATE codex_jobs SET state='utløpt',ticket=NULL WHERE
        (state='venter' AND created<datetime('now','-1 hour')) OR
        (state='kjører' AND started<datetime('now','-15 minutes'))""")
    db.execute("CREATE TABLE IF NOT EXISTS runner (id INTEGER PRIMARY KEY,seen TEXT)")


def automatic(project, role, event, focus):
    if project not in teams.TEAMS or role not in MODES or not os.getenv("RUNNER_KEY"):
        return
    with f.database() as db:
        init(db)
        if not db.execute(
            "SELECT 1 FROM runner WHERE seen>=datetime('now','-2 minutes')"
        ).fetchone():
            return
        if db.execute(
            "SELECT 1 FROM switches WHERE key='auto' AND enabled=0"
        ).fetchone():
            return
        if (
            db.execute(
                "SELECT count(*) FROM triggers WHERE date(created)=date('now')"
            ).fetchone()[0]
            >= 5
        ):
            return
        if db.execute(
            "INSERT OR IGNORE INTO triggers(event) VALUES (?)", (project + ":" + event,)
        ).rowcount:
            db.execute(
                "INSERT INTO codex_jobs(project,mode,focus) VALUES(?,?,?)",
                (project, role, focus[:500]),
            )


def request(project, mode, focus="", preference="auto", discussion=None):
    if preference not in ("auto", "api"):
        raise ValueError("Ugyldig tilgang")
    if mode == "discovery" and project in teams.TEAMS:
        return sum(
            request(project, k, focus, preference, discussion)
            for k in ["feedback", "research", "pilot"]
        )
    if mode == "team" and project in teams.TEAMS:
        return sum(
            request(project, k, focus, preference, discussion)
            for k in dict.fromkeys(teams.TEAMS[project]["roles"] + ["manager"])
        )
    if project not in teams.TEAMS or mode not in MODES:
        raise ValueError("Ukjent oppdrag")
    with f.database() as db:
        init(db)
        return db.execute(
            """INSERT INTO codex_jobs(project,mode,focus,preference,discussion)
         SELECT ?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM codex_jobs WHERE project=? AND mode=? AND state IN ('venter','kjører'))""",
            (project, mode, focus[:500], preference, discussion, project, mode),
        ).rowcount


def claim(chat=True, api=False):
    with f.database() as db:
        init(db)
        db.execute(
            "INSERT OR REPLACE INTO capabilities VALUES(1,?,?,CURRENT_TIMESTAMP)",
            (int(chat), int(api)),
        )
        if not (chat or api):
            db.execute("DELETE FROM runner")
            return {}
        db.execute("INSERT OR REPLACE INTO runner VALUES(1,CURRENT_TIMESTAMP)")
        import requestflow

        requestflow.tick(db)
        row = db.execute(
            """UPDATE codex_jobs SET state='kjører',started=CURRENT_TIMESTAMP,ticket=?
        WHERE id=(SELECT min(id) FROM codex_jobs WHERE state='venter' AND (preference='auto' OR ?=1))
        RETURNING id,project,mode,ticket,focus,preference,discussion""",
            (secrets.token_urlsafe(32), int(api)),
        ).fetchone()
        return dict(row) if row else {}


def finish(job, ticket, body, ok, used="ukjent"):
    if used not in ("ChatGPT", "API", "API-reserve", "ingen", "ukjent"):
        raise ValueError("invalid")
    f.check(body, ticket)
    with f.database() as db:
        init(db)
        row = db.execute(
            """UPDATE codex_jobs SET result=?,state=?,ticket=NULL,used=?
        WHERE id=? AND ticket=? AND state='kjører' RETURNING project,mode,discussion,focus""",
            (body, "ferdig" if ok else "feilet", used, job, ticket),
        ).fetchone()
        import requestflow

        if row and requestflow.evaluate(db, job, body, ok):
            return
        if ok and row:
            board.received(db, job)
        if not row:
            raise ValueError("Oppdraget er utløpt eller ferdig")
        f.record(
            db,
            row["discussion"] or row["project"],
            row["focus"] if row["discussion"] else "codex/" + str(job),
            "codex-" + row["mode"],
            "birger",
            "standup" if ok and row["mode"] == "manager" else "note",
            body,
        )


def panel(csrf):
    with f.database() as db:
        init(db)
        active = db.execute(
            "SELECT 1 FROM runner WHERE seen>=datetime('now','-2 minutes')"
        ).fetchone()
        caps = db.execute(
            "SELECT * FROM capabilities WHERE seen>=datetime('now','-2 minutes')"
        ).fetchone()
        db.execute(
            "SELECT 1 FROM runner_status WHERE seen>=datetime('now','-2 minutes')"
        ).fetchone()
        auto = not db.execute(
            "SELECT 1 FROM switches WHERE key='auto' AND enabled=0"
        ).fetchone()
        jobs = db.execute(
            "SELECT * FROM codex_jobs ORDER BY id DESC LIMIT 8"
        ).fetchall()
    h = escape
    api = bool(caps and caps["api"])
    chat = bool(caps and caps["chat"])
    status = (
        "ChatGPT tilkoblet"
        if chat
        else ("ChatGPT ikke innlogget" if caps else "Venter på forbindelse")
    )
    status += " · " + (
        "API tilgjengelig"
        if api
        else "API ikke konfigurert"
        if caps
        else "API-status ukjent"
    )
    disabled = "" if active else "disabled"
    api_disabled = "" if api else "disabled"

    def options(mapping):
        return "".join(
            f'<option value="{h(k)}">{h(v)}</option>' for k, v in mapping.items()
        )

    html = f"""<section><b>Codex</b> · {status}
    <p>Velg et repo og få en vurdering basert på siste GitHub-oversikt. Oppdraget endrer ingen filer.</p>
    <style>select,button,input,textarea{{font:inherit;border-radius:7px;padding:9px;border:1px solid #adc7bf;max-width:100%;margin:3px}}button{{background:#09594d;color:white;cursor:pointer}}textarea{{width:90%}}</style>
    <form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}">
    <input type="hidden" name="kind" value="codex">
    <select name="project" aria-label="Velg repo">{options({k: k.split("/")[-1] for k in teams.TEAMS})}</select>
    <select name="mode" aria-label="Velg oppdrag"><option value="team">Hele repoteamet</option><option value="discovery">Brukerinnsikt · 3 roller</option>{options(MODES)}</select>
    <input name="focus" maxlength="500" placeholder="Hva bør vi undersøke?" aria-label="Tema">
    <select name="preference" aria-label="Tilgang"><option value="auto">ChatGPT først · API som reserve</option><option value="api" {api_disabled}>Betalt API direkte</option></select>
    <button {disabled}>Kjør Codex</button><small> Uten aktiv ChatGPT-innlogging bruker vi betalt API hvis nøkkel finnes. Hele teamet bruker én kjøring per rolle.</small></form><form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}"><input type="hidden" name="kind" value="toggle"><input type="hidden" name="enabled" value="{int(not auto)}"><button>{"Pause" if auto else "Aktiver"} automatisk analyse</button> Inntil 5 per UTC-døgn · røde sjekker, nye PR-er og saker</form><small>Lesetilgang · Køen utløper etter én time · <a href="/">Oppdater status</a></small>"""
    for j in jobs:
        html += f"""<details><summary>#{j["id"]} · {h(j["project"])} · {MODES[j["mode"]]} · {h(j["state"])} · {h(j["used"] or ("API" if j["preference"] == "api" else "Automatisk"))}</summary><small>{h(j["created"])} UTC</small><p style="white-space:pre-wrap">{h(j["result"] or "Oppdater for å se svaret.")}</p></details>"""
    return html + "</section>"


async def runner(r):
    from starlette.responses import JSONResponse

    key = os.environ.get("RUNNER_KEY", "")
    if len(key) < 32 or not secrets.compare_digest(
        r.headers.get("authorization", "").encode(), ("Bearer " + key).encode()
    ):
        return JSONResponse({}, 403)
    raw = bytearray()
    async for part in r.stream():
        raw.extend(part)
        if len(raw) > 48000:
            return JSONResponse({}, 413)
    import json

    try:
        data = json.loads(raw)
        if data["op"] == "offline":
            with f.database() as db:
                init(db)
                db.execute("DELETE FROM runner")
                db.execute(
                    "INSERT OR REPLACE INTO runner_status VALUES (1,CURRENT_TIMESTAMP)"
                )
            return JSONResponse({})
        if data["op"] == "claim":
            job = claim(data.get("chat", True) is True, data.get("api") is True)
            if job:
                import requestflow

                review = requestflow.context(job)
                if review:
                    job["context"] = review
                    return JSONResponse(job)
                team = teams.team(job["project"])
                team.pop("standup_board", None)
                prs = team.pop("open_prs")

                def summary(ci):
                    ci = ci or {}
                    return {
                        "state": ci.get("state", "Ukjent"),
                        "failures": [
                            k[:120]
                            for k, v in ci.get("jobs", {}).items()
                            if teams.classify({k: v}) == "Feil"
                        ][:6],
                    }

                team["branch_ci"] = summary(team["branch_ci"])
                team["prs"] = [
                    {
                        "number": p["number"],
                        "title": p["title"][:140],
                        "sha": (p.get("sha") or "")[:12],
                        "draft": p["draft"],
                        "conflict": p["conflict"],
                        "ci": summary(p.get("ci")),
                    }
                    for p in prs
                ]
                import portfolio

                project = job["project"]
                team["focus"] = job.pop("focus")
                team["issues"] = [
                    (x["number"], x["title"][:140])
                    for x in portfolio.portfolio().get(project, {}).get("items", [])
                    if not x["pr"]
                ][:40]
                with f.database() as db:
                    team["handoffs"] = [
                        list(x)
                        for x in db.execute(
                            "SELECT actor,created,substr(body,1,900) FROM events WHERE project=? AND (actor LIKE 'codex%' OR actor='birger') ORDER BY id DESC LIMIT 5",
                            (project,),
                        )
                    ]
                if job["mode"] in (
                    "feedback",
                    "research",
                    "pilot",
                    "analytics",
                    "product",
                    "success",
                    "design",
                ):
                    import discovery
                    import learning

                    team = {
                        "learning": learning.learning(project),
                        "observations": discovery.report(project),
                        **team,
                    }
                    team["limits"] += (
                        " Frivillige svar er ikke unike brukere. Simulering er ikke brukertest. Ikke tilskriv årsak eller effekt uten data."
                    )
                if job.get("discussion"):
                    import forum

                    team["discussion"] = [
                        (x["actor"], x["kind"], x["body"][:800])
                        for x in forum.forum(job["discussion"], team["focus"])[:8]
                    ]
                team = {"standups": board.context(job), **team}
                job["context"] = team
            return JSONResponse(job)
        if data["op"] == "finish":
            finish(
                int(data["id"]),
                data["ticket"],
                data["body"],
                data["ok"] is True,
                data.get("used", "ukjent"),
            )
            return JSONResponse({"received": True})
    except (KeyError, ValueError, TypeError):
        pass
    return JSONResponse({}, 400)
