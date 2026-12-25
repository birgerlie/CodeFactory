"""Voluntary structured observations. Public submissions are unverified and never launch jobs."""

import hashlib
import json
import time
from html import escape
from uuid import uuid4

from starlette.responses import JSONResponse

import ci_status
import factory as f
from project_config import TEAMS

GAME = "https://juleverksted-production.up.railway.app"
PROJECT = "birgerlie/CodeFactory"
ANSWERS = {
    "easy": "Fullførte uten hjelp",
    "help": "Trengte hjelp",
    "stuck": "Kom ikke i mål",
}
MODES = {"room": "Romkode", "local": "Samme skjerm", "solo": "Alene", "menu": "Meny"}
HURDLES = {
    "rules": "Reglene",
    "speed": "Tempoet",
    "keys": "Styringen",
    "room": "Tilkobling",
    "none": "Ingen hindring",
}
KINDS = {
    "interview": "Intervju",
    "observed": "Observert brukertest",
    "support": "Support",
    "simulation": "Simulering",
}


def observations(project):
    with f.database() as db:
        return [
            dict(row)
            for row in db.execute(
                """SELECT id,created,actor,body FROM events WHERE project=? AND kind='feedback' AND actor IN ('external:game','external:research') ORDER BY id DESC LIMIT 20""",
                (project,),
            )
        ]


def capture(project, kind, note):
    if (
        project not in TEAMS
        or kind not in KINDS
        or not note.strip()
        or len(note) > 900
    ):
        raise ValueError("Sjekk felt")
    return f.feedback(
        project,
        "research",
        uuid4().hex,
        KINDS[kind] + " · " + note.strip(),
        "Eiernotat",
    )


async def pulse(r):
    if r.headers.get("origin") != GAME:
        return JSONResponse({}, 403)
    headers = {"Access-Control-Allow-Origin": GAME, "Vary": "Origin"}
    if r.method == "OPTIONS":
        return JSONResponse(
            {},
            headers={
                **headers,
                "Access-Control-Allow-Methods": "POST",
                "Access-Control-Allow-Headers": "Content-Type",
            },
        )
    if r.headers.get("content-type") != "application/json":
        return JSONResponse({}, 415, headers=headers)
    body = bytearray()
    async for chunk in r.stream():
        body.extend(chunk)
        if len(body) > 320:
            return JSONResponse({}, 413, headers=headers)
    try:
        d = json.loads(body)
        if set(d) != {"answer", "mode", "hurdle", "id"} or len(d["id"]) != 36:
            raise ValueError()
        line = " · ".join(
            [MODES[d["mode"]], ANSWERS[d["answer"]], HURDLES[d["hurdle"]]]
        )
        identifier = hashlib.sha256(d["id"].encode()).hexdigest()
    except (AttributeError, TypeError, ValueError, KeyError):
        return JSONResponse({}, 400, headers=headers)
    with f.database() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS survey_limits(slot INTEGER PRIMARY KEY,n INTEGER)"
        )
        slot = int(time.time() // 60)
        db.execute("DELETE FROM survey_limits WHERE slot<?", (slot - 1,))
        n = db.execute(
            "INSERT INTO survey_limits VALUES (?,1) ON CONFLICT(slot) DO UPDATE SET n=n+1 RETURNING n",
            (slot,),
        ).fetchone()[0]
    if n > 30:
        return JSONResponse({}, 429, headers=headers)
    f.feedback(PROJECT, "game", identifier, line, GAME)
    return JSONResponse({"ok": True}, headers=headers)


def report(project):
    with f.database() as db:
        counts = [
            dict(r)
            for r in db.execute(
                """SELECT body,count(*) AS responses FROM events WHERE project=? AND actor='external:game' AND kind='feedback' AND created>=datetime('now','-30 days') GROUP BY body ORDER BY responses DESC,body""",
                (project,),
            )
        ]
    return {"responses_30d": counts, "recent": observations(project)}


def panel(token):
    options = lambda mapping: "".join(
        f'<option value="{escape(k)}">{escape(v)}</option>' for k, v in mapping.items()
    )
    html = f"""<section><details><summary>Feedback og brukerinnsikt</summary>
    <p>Legg inn et anonymisert notat. Ikke ta med navn, kontaktopplysninger eller sensitive data. Notatet deles med prosjektets agenter.</p>
    <form action="/owner" method="post"><input type="hidden" name="csrf" value="{escape(token)}"><input type="hidden" name="kind" value="research">
    <select name="project" aria-label="Prosjekt for innsikt">{options({k: k.split("/")[1] for k in TEAMS})}</select>
    <select name="source" aria-label="Datakilde">{options(KINDS)}</select>
    <textarea maxlength="900" required name="body" placeholder="Hva prøvde brukeren å gjøre? Hva skjedde? Hvilken hjelp trengtes?"></textarea><button>Lagre observasjon</button></form>
    <h3>Nissens juleverksted · siste 30 dager</h3>
    <p>Frivillige svar, ikke unike spillere eller fullføringsrate. Ingen bakgrunnsmåling.</p>"""
    rows = report(PROJECT)["responses_30d"]
    html += (
        "".join(f"<p>{r['responses']} × {escape(r['body'])}</p>" for r in rows)
        or "<p>Ingen svar ennå.</p>"
    )
    return (
        html
        + "<p>Velg «Brukerinnsikt» under Codex for å kjøre feedbackansvarlig, brukerforsker og eksperimentansvarlig i rekkefølge.</p></details></section>"
    )


def brief() -> dict:
    """Read-only Dot brief. Contains no raw feedback, auth data or approval operations."""
    import portfolio

    repos = portfolio.portfolio()
    output = {}
    for project in TEAMS:
        repo = repos.get(project, {})
        alerts = [
            {
                "number": x["number"],
                "url": "https://github.com/"
                + project
                + ("/pull/" if x["pr"] else "/issues/")
                + str(x["number"]),
                "reason": portfolio.advice(x)[1],
                "updated": x["updated"],
                "conflict": x["conflict"],
                "ci": ci_status.badge(x) if x["pr"] else None,
            }
            for x in repo.get("items", [])
            if portfolio.advice(x)[0] < 5
        ]
        with f.database() as db:
            notes = db.execute(
                "SELECT count(*) FROM events WHERE project=? AND kind='feedback' AND actor='external:research' AND body NOT LIKE 'Simulering%' AND created>=datetime('now','-1 day')",
                (project,),
            ).fetchone()[0]
        import learning

        study = learning.learning(project)
        output[project] = {
            "survey_answers_30d": sum(x["responses"] for x in study["signals_30d"]),
            "studies": [
                {
                    "id": c["id"],
                    "phase": c["phase"],
                    "signal": c["results"]["signal"],
                    "before": c["results"]["baseline"]["n"],
                    "after": c["results"]["pilot"]["n"],
                }
                for c in study["cycles"][:6]
            ],
            "goal": TEAMS[project]["goal"],
            "snapshot": repo.get("synced"),
            "branch": ci_status.badge(repo),
            "alerts": alerts,
            "open_dissent": len(f.graph(project, mode="dissent")),
            "notes_24h": notes,
        }
    return {
        "projects": output,
        "voluntary_game_responses_30d": report(PROJECT)["responses_30d"],
    }
