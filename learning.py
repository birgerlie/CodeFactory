"""Owner-controlled, versioned comparisons. Never treat self-selection as causal proof."""

import hashlib
import secrets
import sqlite3
from collections import Counter
from datetime import UTC, datetime
from html import escape as h

from starlette.responses import HTMLResponse

import factory as f
from project_config import TEAMS

# Only the left-hand label and answer options may appear on a shared link.
PUBLIC = {
    "review": "Vi undersøker hva som gjør denne oppgaven vanskelig.",
    "testing": "Vi tester en endring med en liten gruppe.",
    "available": "Vi har gjort en forbedring tilgjengelig. Prøv gjerne på nytt.",
    "paused": "Vi har satt endringen på vent.",
}
TRACKS = {
    "birgerlie/BrandInUse": (
        "BrandInUse",
        ["Importere innhold", "Finne riktig ressurs", "Bruke en mal"],
        "Flere finner riktig bilde uten hjelp når metadata fylles inn automatisk.",
    ),
    "birgerlie/CNE": (
        "Samtalepilot",
        ["Starte samtalen", "Få relevant svar", "Fortsette etter avbrudd"],
        "Flere kan fortsette samtalen uten hjelp når et gammelt utsagn ignoreres.",
    ),
    "birgerlie/SiliconDB": (
        "Databasepilot",
        ["Gjøre et oppslag", "Importere data", "Forstå resultatet"],
        "Flere klarer oppslaget når ventetid og status er tydelig.",
    ),
    "birgerlie/Day2": (
        "Day2",
        ["Koble til konto", "Gjenopprette tilgang", "Publisere innhold"],
        "Flere gjenoppretter tilgang når neste steg vises ved utløpt tilkobling.",
    ),
    "birgerlie/CodeFactory": (
        "Code Factory",
        [
            "Prioritere oppgaver",
            "Finne et vedtak",
            "Overlevere arbeid",
            "Fullføre juleduell",
        ],
        "Flere finner neste handling uten hjelp med et felles standupreferat.",
    ),
}
OUT = {"solo": "Ja, uten hjelp", "help": "Ja, med hjelp", "blocked": "Nei"}
WHY = {
    "none": "Ingenting",
    "unclear": "Jeg forsto ikke neste steg",
    "slow": "Det tok for lang tid",
    "error": "Noe feilet",
    "missing": "Jeg fant ikke det jeg trengte",
    "other": "Noe annet",
}
DECISIONS = {
    "iterate": "Endre og test igjen",
    "stop": "Stopp forsøket",
    "extend": "Utvid pilot",
    "ship": "Anbefal bred utrulling",
}


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS replies (project TEXT, task TEXT, status TEXT, changed TEXT, PRIMARY KEY(project,task));
    CREATE TABLE IF NOT EXISTS channels(project TEXT PRIMARY KEY, token TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS cycles(id INTEGER PRIMARY KEY, project TEXT, goal TEXT, task TEXT,
      hypothesis TEXT, original TEXT, target INTEGER, minimum INTEGER, source TEXT,
      baseline_token TEXT UNIQUE, pilot_token TEXT UNIQUE, phase TEXT, version TEXT, stoprule TEXT,
      started TEXT DEFAULT CURRENT_TIMESTAMP, pilot_at TEXT, closed TEXT, decision TEXT, lesson TEXT, next TEXT);
    CREATE UNIQUE INDEX IF NOT EXISTS active_cycle ON cycles(project,task) WHERE phase!='closed';
    CREATE TABLE IF NOT EXISTS samples(id INTEGER PRIMARY KEY, project TEXT, cycle INTEGER, phase TEXT,
      task TEXT, outcome TEXT, hurdle TEXT, nonce TEXT UNIQUE, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS rate(slot TEXT PRIMARY KEY, count INTEGER);
    """)
    db.executemany(
        "INSERT OR IGNORE INTO channels VALUES(?,?)",
        [(name, secrets.token_urlsafe(24)) for name in TRACKS],
    )


def check_task(p, t):
    if p not in TRACKS or t not in TRACKS[p][1]:
        raise ValueError()


def create(p, task, hypothesis, original, target, minimum, source, stoprule):
    check_task(p, task)
    f.check(hypothesis, original, source, stoprule)
    if not 1 <= target <= 100 or not 1 <= minimum <= 10000:
        raise ValueError()
    with f.database() as db:
        init(db)
        g = f.record(db, p, task, "birger", "all", "goal", hypothesis, source)
        goal = f"goal:{g}"
        f.edge(db, g, goal, "serves", "user:" + TRACKS[p][0])
        f.edge(db, g, goal, "improves", "outcome:" + task)
        f.edge(
            db,
            g,
            goal,
            "measuredBy",
            f"metric:{g} Andel svar med selvstendig fullføring",
        )
        i = db.execute(
            """INSERT INTO cycles(project,goal,task,hypothesis,original,target,minimum,source,baseline_token,phase,stoprule)
        VALUES(?,?,?,?,?,?,?,?,?,'baseline',?)""",
            (
                p,
                goal,
                task,
                hypothesis,
                original,
                target,
                minimum,
                source,
                secrets.token_urlsafe(24),
                stoprule,
            ),
        ).lastrowid
        f.record(
            db,
            p,
            f"Forsøk {i} · {task}",
            "birger",
            "all",
            "standup",
            f"Hypotese · {hypothesis}\nUtgangspunkt · {original}. Mål · +{target} prosentpoeng ved minst {minimum} svar per fase. Stoppregel · {stoprule}\nNeste steg · samle førmåling.",
            source,
        )
        return i


def stats(db, c):
    totals = {}
    for phase in ("baseline", "pilot"):
        counts = Counter()
        reasons = Counter()
        for answer, why, n in db.execute(
            "SELECT outcome,hurdle,count(*) FROM samples WHERE cycle=? AND phase=? GROUP BY outcome,hurdle",
            (c["id"], phase),
        ):
            counts[answer] += n
            reasons[why] += n
        n = sum(counts.values())
        totals[phase] = {
            "n": n,
            "solo": counts["solo"],
            "help": counts["help"],
            "blocked": counts["blocked"],
            "rate": 100 * counts["solo"] / n if n else None,
            "hurdles": dict(reasons),
        }
    a, b = totals.values()
    enough = min(a["n"], b["n"]) >= c["minimum"]
    delta = b["rate"] - a["rate"] if a["n"] and b["n"] else None
    signal = "Trenger flere svar"
    if enough:
        if b["blocked"] * a["n"] > a["blocked"] * b["n"]:
            signal = "Stopp og undersøk flere avbrudd"
        elif delta + 1e-8 >= c["target"]:
            signal = "Mål nådd i utvalget"
        else:
            signal = "Mål ikke nådd i utvalget"
    return dict(**totals, delta=delta, signal=signal)


def advance(p, i, action, detail, choice="", next_step=""):
    f.check(detail)
    with f.database() as db:
        init(db)
        row = db.execute(
            "SELECT * FROM cycles WHERE project=? AND id=?", (p, i)
        ).fetchone()
        if not row or row["phase"] == "closed":
            raise ValueError()
        t = stats(db, row)
        topic = f"Forsøk {i} · {row['task']}"
        if action == "pilot" and row["phase"] == "baseline":
            if (
                detail.strip() == row["original"].strip()
                or t["baseline"]["n"] < row["minimum"]
            ):
                raise ValueError()
            db.execute(
                "UPDATE cycles SET phase='pilot',version=?,pilot_token=?,pilot_at=CURRENT_TIMESTAMP WHERE id=?",
                (detail, secrets.token_urlsafe(24), i),
            )
            f.record(
                db,
                p,
                topic,
                "birger",
                "all",
                "standup",
                f"Førmålingen er låst. Test {detail} på samme oppgave. Stoppregel · "
                + row["stoprule"],
            )
            return
        if action != "learn" or choice not in DECISIONS:
            raise ValueError()
        f.check(next_step)
        if choice in ("ship", "extend") and t["signal"] != "Mål nådd i utvalget":
            raise ValueError()
        db.execute(
            "UPDATE cycles SET phase='closed',closed=CURRENT_TIMESTAMP,decision=?,lesson=?,next=? WHERE id=?",
            (choice, detail, next_step, i),
        )
        body = f"{DECISIONS[choice]} · {t['signal']}\nLæring · {detail}\nNeste handling · {next_step}"
        d = f.record(db, p, topic, "birger", "all", "decision", body)
        f.edge(db, d, f"decision:{d}", "rulesOn", row["goal"])
        if t["delta"] is not None and t["signal"] != "Trenger flere svar":
            metric = db.execute(
                "SELECT object FROM edges WHERE subject=? AND relation='measuredBy'",
                (row["goal"],),
            ).fetchone()[0]
            evidence = f.record(
                db,
                p,
                topic,
                "birger",
                "all",
                "claim",
                f"Frivillig utvalg · {t['baseline']['solo']}/{t['baseline']['n']} før, {t['pilot']['solo']}/{t['pilot']['n']} etter. {t['signal']}. Ikke årsaksbevis.",
                row["version"],
            )
            f.edge(
                db,
                evidence,
                f"evidence:{evidence}",
                "supports" if t["signal"] == "Mål nådd i utvalget" else "contradicts",
                metric,
            )
        f.record(db, p, topic, "birger", "all", "standup", body)


def learning(project: str) -> dict:
    """Read aggregated feedback and experiments, without any share codes."""
    if project not in TRACKS:
        raise ValueError()
    with f.database() as db:
        init(db)
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT id,goal,task,hypothesis,original,target,minimum,phase,version,stoprule,decision,lesson,next FROM cycles WHERE project=? ORDER BY id DESC",
                (project,),
            )
        ]
        for r in rows:
            r["results"] = stats(db, r)
        signals = [
            dict(r)
            for r in db.execute(
                """SELECT task,outcome,hurdle,count(*) AS responses FROM samples WHERE project=? AND phase='discovery' AND created>=datetime('now','-30 days') GROUP BY task,outcome,hurdle ORDER BY responses DESC""",
                (project,),
            )
        ]
        return {
            "cycles": rows,
            "signals_30d": signals,
            "definitions": {"outcome": OUT, "hurdle": WHY},
            "limit": "Frivillige svar, ikke unike personer. Ingen automatisk utrulling.",
        }


def resolve(db, token):
    ch = db.execute("SELECT project FROM channels WHERE token=?", (token,)).fetchone()
    if ch:
        return ch[0], None, "discovery", None
    c = db.execute(
        """SELECT * FROM cycles WHERE (phase='baseline' AND baseline_token=?) OR (phase='pilot' AND pilot_token=?)""",
        (token, token),
    ).fetchone()
    if not c:
        raise ValueError()
    return c["project"], c["id"], c["phase"], c["task"]


def record(token, task, outcome, hurdle, nonce):
    with f.database() as db:
        init(db)
        p, i, phase, expected = resolve(db, token)
        check_task(p, task)
        if expected and task != expected:
            raise ValueError()
        if outcome not in OUT or hurdle not in WHY or len(nonce) != 32:
            raise ValueError()
        slot = token + datetime.now(UTC).strftime("%Y%m%d%H%M")
        db.execute("DELETE FROM rate WHERE substr(slot,-12) < ?", (slot[-12:],))
        if (
            db.execute(
                "INSERT INTO rate VALUES(?,1) ON CONFLICT(slot) DO UPDATE SET count=count+1 RETURNING count",
                (slot,),
            ).fetchone()[0]
            > 30
        ):
            raise ValueError()
        if not db.execute(
            "INSERT OR IGNORE INTO samples(project,cycle,phase,task,outcome,hurdle,nonce) VALUES(?,?,?,?,?,?,?)",
            (p, i, phase, task, outcome, hurdle, nonce),
        ).rowcount:
            return
        eid = f.record(
            db,
            p,
            f"Forsøk {i} · {task}" if i else task,
            "external:survey",
            "feedback",
            "feedback",
            f"{task} · {OUT[outcome]} · {WHY[hurdle]} · {phase}",
            "Frivillig svar",
        )
        if i:
            c = db.execute("SELECT * FROM cycles WHERE id=?", (i,)).fetchone()
            f.edge(db, eid, f"feedback:{eid}", "informs", c["goal"])
            t = stats(db, c)
            if t[phase]["n"] == c["minimum"]:
                f.record(
                    db,
                    p,
                    f"Forsøk {i} · {task}",
                    "feedback",
                    "birger",
                    "standup",
                    f"{phase} · {c['minimum']} svar. "
                    + (
                        "Ta stilling til pilotversjon."
                        if phase == "baseline"
                        else t["signal"] + ". Vurder læring og stoppregel."
                    ),
                )


def opts(mapping):
    return "".join(
        f'<option value="{h(k)}">{h(v)}</option>' for k, v in mapping.items()
    )


def field(title, key, items):
    return f'<label>{h(title)}<select name="{key}" required><option value="">Velg …</option>{opts(items)}</select></label>'


STYLE = """<!doctype html><html lang="nb"><meta charset="utf-8"><meta name="robots" content="noindex,nofollow"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Brukerinnsikt · Code Factory</title><style>
*{box-sizing:border-box}body{max-width:920px;width:92%;margin:5vh auto;color:#163835;background:#f6f4ee;font:16px/1.55 system-ui}h1{font:clamp(32px,5vw,54px) Georgia;letter-spacing:-.04em}section{background:white;border-radius:18px;padding:clamp(14px,3vw,28px);margin:16px 0;overflow-wrap:anywhere}a,b{color:#066653}label{display:block;margin-top:14px;font-weight:600}small{color:#526669}input,button,textarea,select{display:block;width:100%;font:inherit;margin:5px 0;padding:12px;border:1px solid #afcabc;background:white;color:inherit;border-radius:10px}button{cursor:pointer;color:white;background:#075c4b;margin-top:20px}details{border-top:1px solid #dae4df;padding:14px 0}summary{cursor:pointer;font-weight:650}nav{display:flex;flex-wrap:wrap;gap:16px}table{width:100%;font-size:14px;text-align:left}td{padding:8px 0;border-bottom:1px solid #dae4df}.step{color:#94632c;font-size:13px;letter-spacing:.1em;font-weight:700}</style>"""


async def receipt(r):
    with f.database() as db:
        init(db)
        row = db.execute(
            """SELECT s.project,s.task,r.status,r.changed FROM samples s LEFT JOIN replies r ON s.project=r.project AND s.task=r.task WHERE s.nonce=?""",
            (r.path_params["key"],),
        ).fetchone()
    if not row:
        return HTMLResponse("Fant ikke kvitteringen.", 404)
    text = PUBLIC.get(
        row["status"],
        "Svaret ditt er mottatt. Vi har ingen ny oppdatering om denne oppgaven ennå.",
    )
    return HTMLResponse(
        STYLE
        + f"""<section><b>{h(TRACKS[row["project"]][0])}</b><h1>{h(row["task"])}</h1><p>{text}</p><small>{h(row["changed"] or "")} · Felles status for oppgaven. Vi viser ingen enkeltsvar.</small></section></html>"""
    )


async def survey(r):
    token = r.path_params["token"]
    try:
        if r.method == "POST":
            if (
                int(r.headers.get("content-length", "99999")) > 1024
                or r.headers.get("content-type") != "application/x-www-form-urlencoded"
            ):
                raise ValueError()
            data = await r.form()
            if set(data) != {"task", "answer", "hurdle", "nonce"}:
                raise ValueError()
            if len(data["nonce"]) != 32:
                raise ValueError()
            key = hashlib.sha256((token + data["nonce"]).encode()).hexdigest()[:32]
            record(token, data["task"], data["answer"], data["hurdle"], key)
            return HTMLResponse(
                STYLE
                + f'<section><h1>Takk for hjelpen!</h1><p>Svaret er registrert.</p><a href="/receipt/{key}">Følg oppgaven uten e-post</a><p>Lagre lenken for å se om teamet har nytt å fortelle.</p></section></html>'
            )
        with f.database() as db:
            init(db)
            p, _, _, task = resolve(db, token)
        label, tasks, _ = TRACKS[p]
        pick = (
            field("Hva prøvde du å gjøre?", "task", {x: x for x in tasks})
            if not task
            else f'<b>{h(task)}</b><input type="hidden" name="task" value="{h(task)}">'
        )
        return HTMLResponse(
            STYLE
            + f"""<section style="max-width:550px;margin:auto"><b>{h(label)}</b><h1>Hvordan gikk det?</h1>
        <p>Tenk på siste forsøk. Vi bruker svarene til å forbedre løsningen. Det er frivillig å svare.</p>
        <form method="post">{pick}{field("Fikk du det til?", "answer", OUT)}{field("Hva var vanskeligst?", "hurdle", WHY)}
        <input type="hidden" name="nonce" value="{secrets.token_hex(16)}"><button>Send tilbakemelding</button></form>
        <small>Ingen navn eller kontaktfelt. Vi lagrer valgene, tidspunktet og en tilfeldig svarkode. Teamets AI-roller kan analysere resultatene.</small></section></html>"""
        )
    except (ValueError, KeyError, TypeError):
        return HTMLResponse(
            STYLE
            + "<section>Lenken er avsluttet eller svaret er ugyldig.</section></html>",
            400,
        )


def change(form):
    p = form["project"]
    if p not in TRACKS:
        raise ValueError()
    if form["step"] == "reply":
        task = form["task"]
        check_task(p, task)
        status = form["status"]
        if status not in PUBLIC:
            raise ValueError()
        with f.database() as db:
            init(db)
            db.execute(
                "INSERT OR REPLACE INTO replies VALUES(?,?,?,CURRENT_TIMESTAMP)",
                (p, task, status),
            )
            f.record(
                db,
                p,
                task,
                "birger",
                "all",
                "note",
                "Delt på statussiden · " + PUBLIC[status],
            )
    elif form["step"] == "create":
        try:
            create(
                p,
                form["task"],
                form["hypothesis"],
                form["original"],
                int(form["target"]),
                int(form["minimum"]),
                form["source"],
                form["stoprule"],
            )
        except sqlite3.IntegrityError as e:
            raise ValueError("Aktivt forsøk") from e
    elif form["step"] == "rotate":
        with f.database() as db:
            init(db)
            db.execute(
                "UPDATE channels SET token=? WHERE project=?",
                (secrets.token_urlsafe(24), p),
            )
    else:
        advance(
            p,
            int(form["cycle"]),
            form["step"],
            form["detail"],
            form.get("decision", ""),
            form.get("next", ""),
        )
    return "/learn#" + p.split("/")[1]


def page(csrf, base):
    import discovery

    def form(step, i=0):
        return f'<form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}"><input type="hidden" name="kind" value="cycle"><input type="hidden" name="step" value="{step}"><input type="hidden" name="project" value="{h(p)}"><input type="hidden" name="cycle" value="{i}">'

    def link(token):
        url = h(base + "/f/" + token)
        snippet = h(
            f'<a href="{url}" target="_blank" rel="noreferrer noopener">Gi tilbakemelding</a>'
        )
        return f'<a target="_blank" rel="noreferrer" href="{url}">Forhåndsvis skjema ↗</a><input aria-label="Delbar skjemalenke" readonly value="{url}"><details><summary>Legg inn i produktet</summary><p>Vis lenken etter oppgaven eller ved avbrudd. Bruk riktig fase og fjern lenken når forsøket avsluttes.</p><textarea readonly aria-label="HTML">{snippet}</textarea></details>'

    with f.database() as db:
        init(db)
        links = dict(db.execute("SELECT project,token FROM channels"))
        cycles = [
            (dict(c), stats(db, c))
            for c in db.execute("SELECT * FROM cycles ORDER BY id DESC")
        ]
    out = [
        STYLE,
        '<nav><a href="/">Oversikt</a><a href="/requests">Produktstyret</a><a href="/forum">Teamforum</a></nav><h1>Fra innspill til læring</h1><p>Velg én oppgave, mål dagens løsning og prøv en endring. Sammenlign samme spørsmål i begge grupper før du trekker en konklusjon.</p><nav>'
        + "".join(f'<a href="#{k.split("/")[1]}">{k.split("/")[1]}</a>' for k in TRACKS)
        + "</nav>",
    ]
    out.append(
        '<section><small>CODEFACTORY · TEKNISK FORSØK 01</small><h2>Overlevering etter standup</h2><p>Synlige åpne oppgaver gikk fra 0 av 6 til 6 av 6. Feilaktige kvitteringer gikk fra 18 av 18 til 0 av 18. Alle 6 gyldige kvitteringer ble bevart.</p><p>Syntetiske tester i fem prosjektkanaler og Felles. Ingen måling av brukertilfredshet. Neste spørsmål er om du finner oppgaven etter neste standup.</p><a href="https://github.com/birgerlie/CodeFactory/blob/main/test_cycle.py">Se testene</a></section>'
    )
    for p, (_, tasks, hyp) in TRACKS.items():
        name = p.split("/")[1]
        info = learning(p)
        out.append(
            f'<section id="{name}"><div class="step">INNSIKT</div><h2>{name}</h2><p>{h(TEAMS[p]["goal"])}</p><b>Åpen kanal for dette prosjektet</b><p>Del lenken med testere. Alle med lenken kan svare. Ingen tilgang til interne resultater.</p>'
            + link(links[p])
        )
        out.append(
            "<details><summary>Erstatt lenken hvis den er delt feil</summary>"
            + form("rotate")
            + "<button>Deaktiver gammel lenke og lag ny</button></form></details>"
        )
        out.append(
            "<details><summary>Gi svar tilbake til brukerne</summary>"
            + form("reply")
            + field("Oppgave", "task", {x: x for x in tasks})
            + field(
                "Vis denne statusen til alle med kvittering for oppgaven",
                "status",
                PUBLIC,
            )
            + "<button>Publiser status på kvitteringene</button></form></details>"
        )
        out.append("<h3>Signaler siste 30 dager</h3>")
        out.append(
            "".join(
                f"<p>{s['responses']} × {h(s['task'])} · {OUT[s['outcome']]} · {WHY[s['hurdle']]}</p>"
                for s in info["signals_30d"]
            )
            or "<small>Ingen svar fra den åpne kanalen ennå.</small>"
        )
        if p == discovery.PROJECT:
            game = discovery.report(p)["responses_30d"]
            out.append(
                "<h3>Nissens juleverksted</h3>"
                + (
                    "".join(f"<p>{x['responses']} × {h(x['body'])}</p>" for x in game)
                    or "<small>Ingen spillsvar ennå.</small>"
                )
            )
        out.append(
            "<details><summary>Intervjuer og observasjoner</summary>"
            + form("note").replace('value="cycle"', 'value="research"')
            + field("Kilde", "source", discovery.KINDS)
            + '<label>Hva gjorde brukeren?<textarea required name="body" maxlength="900" placeholder="Utelat personopplysninger. Notatet er synlig for teamets AI-roller."></textarea></label><button>Lagre notat</button></form>'
        )
        for x in discovery.observations(p):
            if x["actor"] == "external:research":
                out.append(f"<p>#{x['id']} · {h(x['body'])}</p>")
        out.append("</details>")
        for c, t in cycles:
            if c["project"] != p:
                continue
            i = c["id"]
            phase = c["phase"]
            out.append(
                f"<h3>#{i} · {h(c['task'])}</h3><b>{h(c['hypothesis'])}</b><p>{h(c['source'])} · Stoppregel · {h(c['stoprule'])}</p>"
            )
            out.append(
                f"<p>Mål · +{c['target']} prosentpoeng uten hjelp. Minst {c['minimum']} svar per fase.</p><table><tr><th>Versjon</th><th>Uten hjelp</th><th>Med hjelp</th><th>Avbrutt</th></tr>"
            )
            for k, v in [("baseline", "original"), ("pilot", "version")]:
                a = t[k]
                rate = f"{a['rate']:.1f} %" if a["n"] else "–"
                out.append(
                    f"<tr><td>{h(c[v] or 'Venter')}</td><td>{a['solo']}/{a['n']} · {rate}</td><td>{a['help']}</td><td>{a['blocked']}</td></tr>"
                )
            delta = "" if t["delta"] is None else f" · {t['delta']:+.1f} prosentpoeng"
            out.append(
                f"</table><p><b>{t['signal']}{delta}</b></p><small>Frivillig utvalg. Dette er svar, ikke unike brukere eller bevis på årsak.</small>"
            )
            for phase_key, caption in [("baseline", "Før"), ("pilot", "Etter")]:
                if t[phase_key]["n"]:
                    out.append(
                        "<p>"
                        + caption
                        + " · "
                        + ", ".join(
                            f"{WHY[k]} ({n})"
                            for k, n in t[phase_key]["hurdles"].items()
                        )
                        + "</p>"
                    )
            if phase == "closed":
                out.append(
                    f"<p><b>{DECISIONS[c['decision']]}</b> · {h(c['lesson'])}</p><p>Neste handling · {h(c['next'])}</p>"
                )
                continue
            out.append(
                "<h3>"
                + ("Førmåling" if phase == "baseline" else "Pilotmåling")
                + "</h3>"
                + link(c[phase + "_token"])
            )
            if phase == "baseline" and t["baseline"]["n"] >= c["minimum"]:
                out.append(
                    form("pilot", i)
                    + '<label>Hva er endret? Oppgi testet versjon og PR.<input name="detail" maxlength="300" required></label><button>Lås førmåling og lag pilotlenke</button></form>'
                )
            choices = (
                DECISIONS
                if t["signal"] == "Mål nådd i utvalget"
                else {k: DECISIONS[k] for k in ("stop", "iterate")}
            )
            out.append(
                "<details><summary>Lær og velg neste steg</summary>"
                + form("learn", i)
                + field("Beslutning", "decision", choices)
                + '<label>Hva lærte vi, og hva taler imot?<textarea required name="detail" maxlength="900"></textarea></label><label>Neste handling og ansvarlig<input required name="next" maxlength="350"></label><small>Avslutter skjemaet og deler med tavlen. Endrer ingen produktversjon.</small><button>Lagre beslutning og avslutt</button></form></details>'
            )
        out.append(
            "<details><summary>Start et nytt forsøk</summary>"
            + form("create")
            + field("Hvilken oppgave?", "task", {k: k for k in tasks})
            + f'<label>Hypotese<textarea required name="hypothesis" maxlength="500" placeholder="{h(hyp)}"></textarea></label><label>Kilde eller innspill-ID<input required maxlength="220" name="source"></label><label>Dagens versjon<input required maxlength="140" name="original"></label><label>Mål i prosentpoeng<input required name="target" type="number" min="1" max="100" value="10"></label><label>Minste antall svar per fase<input required name="minimum" type="number" min="1" max="10000" value="10"></label><label>Når skal vi stoppe?<input name="stoprule" required maxlength="280" placeholder="Eksempel: flere avbrudd eller tap av data"></label><small>Grensene er forslag. Du vurderer stoppregelen selv. Ett aktivt forsøk per oppgave.</small><button>Opprett målkort og førmåling</button></form></details></section>'
        )
    return "".join(out) + "</html>"
