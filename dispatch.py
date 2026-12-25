"""Owner jobs and bounded GitHub triggers. No shell commands or free-form prompts over the wire."""

import json
import os
import secrets
from html import escape

import board
import build_roles
import factory as f
import model_management as models
import model_selection as selection
import teams
from benchmarks import library as benchmarks
from benchmarks import view as benchmark_view

MODES = build_roles.role_labels()
# Stable IDs preserve the original Codex capability row and historical jobs.
PROVIDERS = {"codex": (1, "RUNNER_KEY"), "claude": (2, "CLAUDE_RUNNER_KEY")}


def authenticated_provider(header):
    matches = [
        name
        for name, (_, variable) in PROVIDERS.items()
        if len(key := os.getenv(variable, "")) >= 32
        and secrets.compare_digest(header.encode(), ("Bearer " + key).encode())
    ]
    return matches[0] if len(matches) == 1 else None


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
    # Serialize additive migrations across the two polling workers.
    db.execute("INSERT OR IGNORE INTO switches VALUES ('auto',0)")
    columns = {row[1] for row in db.execute("PRAGMA table_info(codex_jobs)")}
    for key, definition in [
        ("preference", "TEXT DEFAULT 'auto'"),
        ("used", "TEXT"),
        ("discussion", "TEXT"),
        ("provider", "TEXT NOT NULL DEFAULT 'codex'"),
        *models.COLUMNS,
        *benchmarks.COLUMNS,
    ]:
        if key not in columns:
            db.execute(f"ALTER TABLE codex_jobs ADD COLUMN {key} {definition}")
    models.init(db)
    benchmarks.init(db)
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


def roles_for(project, mode):
    if project not in teams.TEAMS:
        raise ValueError("Ukjent prosjekt")
    if mode == "team":
        return list(dict.fromkeys([*teams.TEAMS[project]["roles"], "manager"]))
    if mode == "discovery":
        return ["feedback", "research", "pilot"]
    if mode not in MODES:
        raise ValueError("Ukjent rolle")
    return [mode]


def request(
    project, mode, focus="", preference="auto", discussion=None, provider="codex"
):
    if preference.startswith("bench/"):
        if mode != "qa" or discussion:
            raise ValueError("Ugyldig test")
        with f.database() as db:
            init(db)
            return benchmarks.schedule(db, project, preference, models.available(db))
    if preference.startswith(("model/", "rate/")):
        automatic = preference in (selection.ROUTE, selection.PREVIEW)
        if discussion or (mode not in MODES and not automatic) or len(focus) > 500:
            raise ValueError("Velg en enkeltrolle og et kort tema")
        roles = roles_for(project, mode)
        try:
            with f.database() as db:
                init(db)
                if preference == selection.PREVIEW:
                    catalog = models.available(db)
                    decisions = [
                        models.automatic_choice(
                            db, role, focus, catalog, project=project
                        )
                        for role in roles
                    ]
                    models.save_preview(db, project, decisions)
                    return 0
                if automatic:
                    db.execute("DELETE FROM model_preview")
                return sum(
                    models.submit(db, project, role, focus, preference)
                    for role in roles
                )
        except selection.Unavailable as exc:
            # The transaction above has rolled back, including any earlier team roles.
            with f.database() as db:
                init(db)
                models.save_preview(db, project, error=str(exc))
            return 0
    # The existing owner form sends one route through its preference field.
    if preference == "claude":
        provider, preference = "claude", "auto"
    if provider not in PROVIDERS or (provider != "codex" and preference == "api"):
        raise ValueError("Ugyldig leverandør")
    if preference not in ("auto", "api"):
        raise ValueError("Ugyldig tilgang")
    roles = roles_for(project, mode)
    if mode not in MODES:
        return sum(
            request(project, k, focus, preference, discussion, provider) for k in roles
        )
    with f.database() as db:
        init(db)
        return db.execute(
            """INSERT INTO codex_jobs(project,mode,focus,preference,discussion,provider)
         SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM codex_jobs WHERE project=? AND mode=? AND provider=? AND series IS NULL AND state IN ('venter','kjører'))""",
            (
                project,
                mode,
                focus[:500],
                preference,
                discussion,
                provider,
                project,
                mode,
                provider,
            ),
        ).rowcount


def claim(chat=True, api=False, provider="codex", catalog=None, suite=None):
    if provider not in PROVIDERS or (provider != "codex" and api):
        raise ValueError("Ugyldig leverandør")
    with f.database() as db:
        init(db)
        db.execute(
            "INSERT OR REPLACE INTO capabilities VALUES(?,?,?,CURRENT_TIMESTAMP)",
            (PROVIDERS[provider][0], int(chat), int(api)),
        )
        advertised = models.heartbeat(db, provider, catalog, chat)
        compatible = benchmarks.heartbeat(db, provider, suite)
        # Existing automatic pilot reviews are explicitly tied to Codex.
        if provider == "codex":
            if not (chat or api):
                db.execute("DELETE FROM runner")
                return {}
            db.execute("INSERT OR REPLACE INTO runner VALUES(1,CURRENT_TIMESTAMP)")
            import requestflow

            requestflow.tick(db)
        elif not chat:
            return {}
        row = db.execute(
            """UPDATE codex_jobs SET state='kjører',started=CURRENT_TIMESTAMP,ticket=?
        WHERE id=(SELECT id FROM codex_jobs WHERE (series IS NULL OR ?=1) AND state='venter' AND provider=? AND (preference='auto' OR ?=1)
            AND (model IS NULL OR EXISTS (
                SELECT 1 FROM json_each(?) catalog WHERE catalog.key=codex_jobs.model
                AND effort IN (SELECT value FROM json_each(catalog.value))
                AND (fast=0 OR 'fast' IN (SELECT value FROM json_each(catalog.value)))))
            ORDER BY (series IS NOT NULL),id LIMIT 1)
        RETURNING id,project,mode,ticket,focus,preference,discussion,provider,model,effort,fast,batch,exercise""",
            (
                secrets.token_urlsafe(32),
                compatible,
                provider,
                int(api),
                json.dumps(advertised),
            ),
        ).fetchone()
        return dict(row) if row else {}


def finish(job, ticket, body, ok, used="ukjent", provider="codex", metrics=None):
    if provider not in PROVIDERS:
        raise ValueError("invalid provider")
    allowed = (
        {"Claude"}
        if provider == "claude"
        else {"ChatGPT", "API", "API-reserve", "ingen", "ukjent"}
    )
    if used not in allowed:
        raise ValueError("invalid")
    f.check(body, ticket)
    with f.database() as db:
        init(db)
        measured = models.measurement(metrics)
        requested = db.execute(
            "SELECT model FROM codex_jobs WHERE id=? AND provider=?", (job, provider)
        ).fetchone()
        if (
            requested
            and requested[0]
            and ok
            and measured.get("version") != models.MODELS[requested[0]][1]
        ):
            body, ok = (
                "Modellversjon kunne ikke bekreftes. Resultatet er utelatt.",
                False,
            )
        row = db.execute(
            """UPDATE codex_jobs SET metrics=?,result=?,state=?,ticket=NULL,used=?
        WHERE id=? AND ticket=? AND provider=? AND state='kjører' RETURNING project,mode,discussion,focus,exercise""",
            (
                json.dumps(measured),
                body,
                "ferdig" if ok else "feilet",
                used,
                job,
                ticket,
                provider,
            ),
        ).fetchone()
        import requestflow

        if row and row["exercise"]:
            if ok:
                verdict = benchmarks.assess(row["exercise"], body, measured)
                db.execute(
                    "UPDATE codex_jobs SET verdict=? WHERE id=?",
                    (json.dumps(verdict), job),
                )
            return
        if row and requestflow.evaluate(db, job, body, ok):
            return
        if ok and row:
            board.received(db, job)
        if not row:
            raise ValueError("Oppdraget er utløpt eller ferdig")
        f.record(
            db,
            row["discussion"] or row["project"],
            row["focus"] if row["discussion"] else provider + "/" + str(job),
            provider + "-" + row["mode"],
            "birger",
            "standup" if ok and row["mode"] == "manager" else "note",
            body,
        )


def panel(csrf):
    with f.database() as db:
        init(db)
        recent = {
            row["id"]: row
            for row in db.execute(
                "SELECT * FROM capabilities WHERE seen>=datetime('now','-2 minutes')"
            )
        }
        caps = recent.get(PROVIDERS["codex"][0])
        claude = recent.get(PROVIDERS["claude"][0])
        auto = not db.execute(
            "SELECT 1 FROM switches WHERE key='auto' AND enabled=0"
        ).fetchone()
        jobs = db.execute(
            "SELECT * FROM codex_jobs WHERE series IS NULL ORDER BY id DESC LIMIT 8"
        ).fetchall()
        comparisons = {
            j["batch"]: models.comparison(db, j["batch"]) for j in jobs if j["batch"]
        }
        catalog = models.available(db)
        previous = models.last_preview(db)
        trials = benchmark_view.panel(db, csrf, catalog)
        management = models.panel(
            db,
            csrf,
            "".join(
                f'<option value="{escape(k)}">{escape(k.split("/")[-1])}</option>'
                for k in teams.TEAMS
            ),
            "".join(
                f'<option value="{escape(k)}">{escape(v)}</option>'
                for k, v in MODES.items()
            ),
            recent_ids={j["id"] for j in jobs},
        )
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
    claude_ready = bool(claude and claude["chat"])
    claude_status = (
        "Tilkoblet"
        if claude_ready
        else ("Ikke innlogget" if claude else "Venter på forbindelse")
    )
    disabled = "" if chat or api or claude_ready else "disabled"
    codex_disabled = "" if chat or api else "disabled"
    claude_disabled = "" if claude_ready else "disabled"
    api_disabled = "" if api else "disabled"

    def options(mapping):
        return "".join(
            f'<option value="{h(k)}">{h(v)}</option>' for k, v in mapping.items()
        )

    html = f"""<section><b>Codex</b> · {status}<br><b>Claude</b> · {claude_status}
    {previous}
    <p>Velg et repo og få en vurdering basert på siste GitHub-oversikt. Oppdraget endrer ingen filer.</p>
    <style>select,button,input,textarea{{font:inherit;border-radius:7px;padding:9px;border:1px solid #adc7bf;max-width:100%;margin:3px}}button{{background:#09594d;color:white;cursor:pointer}}textarea{{width:90%}}</style>
    <form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}">
    <input type="hidden" name="kind" value="codex">
    <select name="project" aria-label="Velg repo">{options({k: k.split("/")[-1] for k in teams.TEAMS})}</select>
    <select name="mode" aria-label="Velg oppdrag"><option value="team">Hele repoteamet</option><option value="discovery">Brukerinnsikt · 3 roller</option>{options(MODES)}</select>
    <input name="focus" maxlength="500" placeholder="Hva bør vi undersøke?" aria-label="Tema">
    <select name="preference" aria-label="Tilgang">{models.automatic_option(catalog)}<option value="auto" {codex_disabled}>Codex · ChatGPT først</option><option value="api" {api_disabled}>Codex · Betalt API direkte</option><option value="claude" {claude_disabled}>Claude · abonnement</option></select>
    <button {disabled}>Kjør oppdrag</button><small> Automatisk velger Claude eller Codex per rolle blant tilkoblede abonnementer. «Codex · ChatGPT først» kan bruke betalt API som reserve. Hele teamet bruker én kjøring per rolle.</small></form><form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}"><input type="hidden" name="kind" value="toggle"><input type="hidden" name="enabled" value="{int(not auto)}"><button>{"Pause" if auto else "Aktiver"} automatisk Codex-analyse</button> Inntil 5 per UTC-døgn · røde sjekker, nye PR-er og saker</form><small>Lesetilgang · Køen utløper etter én time · <a href="/">Oppdater status</a></small>"""
    html += management + trials
    for j in jobs:
        batch = (
            (" · " + j["batch"][:8] + " · " + comparisons[j["batch"]])
            if j["batch"]
            else ""
        )
        effort = " · " + h(j["effort"]) if j["effort"] else ""
        html += f"""<details><summary>#{j["id"]} · {h(j["project"])} · {h((j["model"] or j["provider"]).title())}{effort} · {MODES[j["mode"]]} · {h(j["state"])} · {h(j["used"] or ("API" if j["preference"] == "api" else "Automatisk"))}</summary><small id="job-{j["id"]}">{h(j["created"])} UTC{h(batch)}</small>{models.details(j, csrf)}<p style="white-space:pre-wrap">{h(j["result"] or "Oppdater for å se svaret.")}</p></details>"""
    return html + "</section>"


async def runner(r):
    from starlette.responses import JSONResponse

    provider = authenticated_provider(r.headers.get("authorization", ""))
    if not provider:
        return JSONResponse({}, 403)
    raw = bytearray()
    async for part in r.stream():
        raw.extend(part)
        if len(raw) > 48000:
            return JSONResponse({}, 413)
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("provider", "codex") != provider:
            return JSONResponse({}, 403)
        if data["op"] == "offline" and provider == "codex":
            with f.database() as db:
                init(db)
                db.execute("DELETE FROM runner")
                db.execute("DELETE FROM capabilities WHERE id=1")
                db.execute(
                    "INSERT OR REPLACE INTO runner_status VALUES (1,CURRENT_TIMESTAMP)"
                )
            return JSONResponse({})
        if data["op"] == "claim":
            job = claim(
                data.get("chat", provider == "codex") is True,
                data.get("api") is True,
                provider,
                data.get("models"),
                data.get("suite"),
            )
            if job and job.get("batch"):
                # Identical inputs. Never include earlier replies or changing project state.
                job["context"] = {"project": job["project"], "focus": job.pop("focus")}
                return JSONResponse(job)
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
                            "SELECT actor,created,substr(body,1,900) FROM events WHERE project=? AND (actor LIKE 'codex%' OR actor LIKE 'claude%' OR actor='birger') ORDER BY id DESC LIMIT 5",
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
                provider,
                data.get("metrics"),
            )
            return JSONResponse({"received": True})
    except (KeyError, ValueError, TypeError):
        pass
    return JSONResponse({}, 400)
