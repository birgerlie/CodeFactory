"""Policy, comparable role jobs and provider-reported usage in the existing queue."""

import json
import math
import re
import secrets
from dataclasses import asdict
from html import escape
from itertools import chain, islice

import model_costs
import model_learning as learning
import model_selection as selection
from runner.model_runtime import LEVELS, MODELS

COLUMNS = (
    ("model", "TEXT"),
    ("effort", "TEXT"),
    ("fast", "INTEGER DEFAULT 0"),
    ("batch", "TEXT"),
    ("reason", "TEXT"),
    ("rating", "INTEGER"),
    ("metrics", "TEXT"),
)
PROFILES = {
    "opus": {
        "architect",
        "backend",
        "database",
        "frontend",
        "principal",
        "refactor",
        "security",
    },
    "fable": {
        "design",
        "feedback",
        "manager",
        "pilot",
        "product",
        "research",
        "strategy",
        "success",
    },
}
HIGH = {"architect", "security", "database", "principal", "release"}
RISK = re.compile(
    r"migras|migrer|migrat|betal|payment|sikkerhet|security|tilgang|auth|datatap|data loss|produksjon|production|rollback|concurren|samtidig|race condition|personvern|privacy"
)
SIMPLE = re.compile(
    r"typo|stavefeil|skrivefeil|navneendring|rename|rett navn|formatering|formatting"
)


def _task_flags(focus):
    text = focus.casefold()
    risky = bool(RISK.search(text))
    simple = not risky and bool(SIMPLE.search(text))
    return risky, simple


def profile(role, focus):
    return _profile(role, *_task_flags(focus))


def _profile(role, risky, simple):
    key = next((key for key, roles in PROFILES.items() if role in roles), "astra")
    if risky:
        return key, "high", "Oppgaven berører risiko"
    if simple:
        return key, "low", "Liten tekst- eller navneendring"
    return key, "high" if role in HIGH else "medium", "Standard for rollen"


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS model_preview(
        id INTEGER PRIMARY KEY CHECK(id=1),project TEXT NOT NULL,
        data TEXT NOT NULL,seen TEXT DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("DELETE FROM model_preview WHERE seen<datetime('now','-2 minutes')")
    db.execute("""CREATE TABLE IF NOT EXISTS model_access(
        provider TEXT PRIMARY KEY, catalog TEXT NOT NULL, seen TEXT NOT NULL)""")


def heartbeat(db, provider, models, online):
    valid = {}
    for name, (vendor, _) in MODELS.items():
        levels = models.get(name) if isinstance(models, dict) else None
        if (
            online
            and vendor == provider
            and isinstance(levels, list)
            and any(x in levels for x in LEVELS)
        ):
            valid[name] = [x for x in LEVELS if x in levels]
            if vendor == "codex" and "fast" in levels:
                valid[name].append("fast")
    db.execute(
        "INSERT OR REPLACE INTO model_access VALUES(?,?,CURRENT_TIMESTAMP)",
        (provider, json.dumps(valid)),
    )
    return valid


def available(db):
    result = {}
    for row in db.execute(
        "SELECT catalog FROM model_access WHERE seen>=datetime('now','-2 minutes')"
    ):
        result.update(json.loads(row[0]))
    return result


def ranked(db, project, role, level, candidates):
    # Only compare owner ratings from complete matched batches, never provider text.
    scores = {k: [] for k in candidates}
    groups = {}
    for row in db.execute(
        """SELECT model,rating,batch,metrics FROM codex_jobs
            WHERE project=? AND mode=? AND effort=? AND batch IS NOT NULL AND series IS NULL
            AND state='ferdig' AND rating IS NOT NULL AND fast=0""",
        (project, role, level),
    ):
        m = json.loads(row["metrics"] or "{}")
        key = row["model"]
        if key in scores and m.get("version") == MODELS[key][1] and m.get("prompt"):
            groups.setdefault((row["batch"], m["prompt"]), {})[key] = row["rating"]
    for group in groups.values():
        if set(group) == set(candidates):
            for k, values in scores.items():
                values.append(group[k])
    if len(candidates) < 2 or min(map(len, scores.values())) < 3:
        return None
    best = max(sum(v) for v in scores.values())
    winners = [k for k, v in scores.items() if sum(v) == best]
    return winners[0] if len(winners) == 1 else None


def task_for(role, focus):
    risky, simple = _task_flags(focus)
    default, level, _ = _profile(role, risky, simple)
    return selection.classify(role, focus, default, level, risky, simple)


def automatic_choice(db, role, focus, catalog=None, *, project=None):
    task = task_for(role, focus)
    history = learning.evidence(db, project, task, task_for)
    if catalog is None:
        catalog = available(db)
    return selection.choose(task, catalog, selection.evidence(db, task.case), history)


def automatic_option(catalog):
    if any(set(selection.LEVELS).intersection(levels) for levels in catalog.values()):
        return f'<option value="{selection.ROUTE}">Automatisk · modell og nivå</option>'
    return ""


def save_preview(db, project, decisions=(), error=""):
    # A single owner, one short-lived snapshot. Do not retain the focus or any HTML.
    # Keep the previous choice schema readable during a rollback. In particular,
    # older clients must never label owner ratings as benchmark passes.
    payload = {"choices": [], "experience": {}, "error": error}
    for index, decision in enumerate(decisions):
        item = asdict(decision)
        history = item.pop("history")
        learned = item.pop("learned")
        if history:
            extra = {"history": history, "learned": learned}
            if learned:
                extra["ranking"], item["ranking"] = item["ranking"], []
            payload["experience"][str(index)] = extra
        payload["choices"].append(item)
    db.execute(
        "INSERT OR REPLACE INTO model_preview(id,project,data) VALUES(1,?,?)",
        (project, json.dumps(payload)),
    )


def last_preview(db):
    row = db.execute("""SELECT project,data,seen FROM model_preview WHERE id=1
        AND seen>=datetime('now','-2 minutes')""").fetchone()
    if not row:
        return ""
    payload = json.loads(row["data"])
    if payload["error"]:
        return f'<p role="alert"><b>Modell utilgjengelig</b> · {escape(payload["error"])} Ingen oppdrag startet.</p>'
    cards = []
    for index, item in enumerate(payload["choices"]):
        item.update(payload.get("experience", {}).get(str(index), {}))
        ranking = tuple((v, selection.Candidate(**c)) for v, c in item.pop("ranking"))
        history = tuple(learning.Experience(**v) for v in item.pop("history", []))
        cards.append(
            preview(selection.Decision(**item, ranking=ranking, history=history))
        )
    return f"""<details id="selection-preview" open><summary><b>Siste forhåndsvisning</b> · {escape(row["project"])} · {escape(row["seen"])} UTC</summary>
        <style>#selection-preview table{{width:100%;white-space:nowrap;text-align:right}}#selection-preview th:first-child{{text-align:left}}#selection-preview tbody tr:first-child{{background:#d9f0e5}}#selection-preview th,#selection-preview td{{padding:7px;border-bottom:1px solid #bdd3cd}}</style>
        <p>Ingen oppdrag ble startet av forhåndsvisningen. Valget beregnes på nytt ved innsending.</p>
        {"".join(cards)}<details><summary>Slik vektes målingene</summary>{POLICY}</details></details>"""


def preview_form(csrf, projects, roles):
    return f"""<details><summary>Forhåndsvis automatisk valg</summary>
    <p>Se anbefalingen uten å starte oppdrag. Den vises øverst i to minutter.</p>
    <form method="post" action="/owner">
    <input type="hidden" name="csrf" value="{escape(csrf)}"><input type="hidden" name="kind" value="codex">
    <input type="hidden" name="preference" value="{selection.PREVIEW}">
    <select aria-label="Forhåndsvis repo" name="project">{projects}</select>
    <select aria-label="Forhåndsvis rolle" name="mode">{roles}<option value="team">Hele repoteamet</option><option value="discovery">Brukerinnsikt · 3 roller</option></select>
    <textarea name="focus" aria-label="Oppgave for forhåndsvisning" placeholder="Beskriv oppgaven" maxlength="500"></textarea>
    <button>Vis anbefaling</button></form></details>"""


def _has_active_job(db, project, role, models):
    if not models:
        return False
    marks = ",".join("?" for _ in models)
    return (
        db.execute(
            f"""SELECT 1 FROM codex_jobs
        WHERE project=? AND mode=? AND series IS NULL
        AND state IN ('venter','kjører')
        AND model IN ({marks}) LIMIT 1""",
            (project, role, *models),
        ).fetchone()
        is not None
    )


def submit(db, project, role, focus, route):
    parts = route.split("/")
    if len(parts) != 3:
        raise ValueError("Ugyldig modellvalg")
    action, choice, level = parts
    if action == "rate":
        if level not in {"1", "2", "3", "4", "5", "clear"} or not re.fullmatch(
            r"[0-9]{1,18}", choice
        ):
            raise ValueError("Ugyldig vurdering")
        changed = db.execute(
            """UPDATE codex_jobs SET rating=? WHERE id=? AND project=?
            AND mode=? AND state='ferdig' AND model IS NOT NULL AND series IS NULL""",
            (None if level == "clear" else int(level), choice, project, role),
        ).rowcount
        if changed:
            db.execute("DELETE FROM model_preview WHERE project=?", (project,))
        return changed
    if (
        action != "model"
        or (not focus.strip() and route != selection.ROUTE)
        or len(focus) > 500
    ):
        raise ValueError("Velg rolle og oppgave")
    default, automatic, reason = profile(role, focus)
    fast = choice == "astra-fast"
    if fast:
        choice = "astra"
    if level == "auto":
        level = automatic
    else:
        reason = "Manuelt nivå"
    if level not in LEVELS:
        raise ValueError("Ugyldig nivå")
    catalog = available(db)
    if route == selection.ROUTE:
        decision = automatic_choice(db, role, focus, catalog, project=project)
        keys = [decision.model]
        level = decision.level
        reason = decision.reason
    elif choice in ("profile", "history"):
        eligible = [k for k in MODELS if level in catalog.get(k, ())]
        best = (
            ranked(db, project, role, level, eligible) if choice == "history" else None
        )
        keys = [best or default]
        reason += " · vurderte sammenligninger" if best else " · rolleprofil"
    elif choice == "compare":
        keys = list(MODELS)
    elif choice == "review":
        keys = [default, "opus" if default == "astra" else "astra"]
    else:
        keys = [choice]
    if any(level not in catalog.get(k, ()) for k in keys) or (
        fast and "fast" not in catalog["astra"]
    ):
        raise ValueError("Valgt modell eller nivå er utilgjengelig")
    batch = secrets.token_hex(8) if len(keys) > 1 else None
    if _has_active_job(db, project, role, keys):
        return 0
    for key in keys:
        db.execute(
            """INSERT INTO codex_jobs(project,mode,focus,provider,model,effort,fast,batch,reason)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                project,
                role,
                focus,
                MODELS[key][0],
                key,
                level,
                int(fast),
                batch,
                reason,
            ),
        )
    return len(keys)


def measurement(data):
    if not isinstance(data, dict):
        return {}
    result = {}
    for key in ("input", "output", "cached", "cache_write", "reasoning", "elapsed_ms"):
        n = data.get(key)
        if type(n) is int and 0 <= n < 10**12:
            result[key] = n
    cost = data.get("cost")
    if type(cost) in (int, float) and 0 <= cost < 100000 and math.isfinite(cost):
        result["cost"] = cost
    if re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}", str(data.get("version") or "")):
        result["version"] = str(data["version"])
    if data.get("source") in ("cli", "reported", "unknown"):
        result["source"] = data["source"]
    if re.fullmatch("[a-f0-9]{64}", str(data.get("prompt") or "")):
        result["prompt"] = data["prompt"]
    return result


def number(value):
    return "–" if value is None else f"{value:,}".replace(",", " ")


def usage(metrics, started=None, fast=False):
    m = json.loads(metrics or "{}")
    if not m:
        return ""
    source = {"cli": "CLI-valg", "reported": "rapportert", "unknown": "ukjent"}.get(
        m.get("source"), "ukjent"
    )
    version = escape(m.get("version", "ukjent"))
    time = f"{m['elapsed_ms'] / 1000:.1f} s" if "elapsed_ms" in m else "–"
    q = model_costs.estimate(m, started, fast)
    cost = (
        f" · estimert USD {model_costs.usd(q.usd)} (priser {q.card})"
        if q
        else " · estimat mangler"
    )
    if "cost" in m:
        cost += f" · oppgitt av klienten USD {model_costs.usd(m['cost'])}"
    return f"<p><b>{version}</b> ({source}) · {time}{cost}<br>Tokens inn {number(m.get('input'))} · fra cache {number(m.get('cached'))} · ut {number(m.get('output'))} · resonnering {number(m.get('reasoning'))}</p>"


def summary(db):
    # SQLite sums whole units before conversion to USD. No historical row is rewritten.
    def nano_usd(metrics, started, fast):
        q = model_costs.estimate(json.loads(metrics), started, fast)
        return int(q.usd * 1_000_000_000) if q else None

    db.create_function("nano_usd", 3, nano_usd)
    return db.execute("""WITH measured AS MATERIALIZED (
          SELECT metrics, provider, rating, nano_usd(metrics,coalesce(started,created),fast) AS amount
          FROM codex_jobs WHERE json_extract(metrics,'$.input') IS NOT NULL
        )
        SELECT coalesce(json_extract(metrics,'$.version'),provider) version,
        count(*) jobs, sum(json_extract(metrics,'$.input')) incoming,
        sum(json_extract(metrics,'$.cached')) cached, sum(json_extract(metrics,'$.output')) outgoing,
        avg(rating) rating, count(rating) votes, sum(json_extract(metrics,'$.cost')) cost,
        count(json_extract(metrics,'$.cost')) estimates, count(amount) priced,
        CASE WHEN count(amount)=count(*) THEN sum(amount)/1000000000.0 END estimated_usd
        FROM measured
        GROUP BY version ORDER BY incoming DESC""").fetchall()


def comparison(db, batch):
    rows = db.execute(
        "SELECT state,metrics FROM codex_jobs WHERE batch=?", (batch,)
    ).fetchall()
    hashes = [json.loads(r["metrics"] or "{}").get("prompt") for r in rows]
    if any(r["state"] in ("venter", "kjører") for r in rows):
        return "Pågår"
    if any(r["state"] != "ferdig" for r in rows) or not all(hashes):
        return "Ufullstendig"
    return (
        "Identisk oppgavetekst"
        if len(set(hashes)) == 1
        else "Ulik tekst – utelat fra sammenligning"
    )


def details(job, csrf):
    text = usage(job["metrics"], job["started"] or job["created"], job["fast"])
    if not job["model"]:
        return text
    speed = " · Fast bestilt" if job["fast"] else ""
    text += f"<p>{escape(job['model'].title())} · {escape(job['effort'])}{speed} · {escape(job['reason'])}</p>"
    if job["state"] == "ferdig":
        fields = {
            "kind": "codex",
            "csrf": csrf,
            "project": job["project"],
            "mode": job["mode"],
        }
        text += f'<form action="/owner#job-{job["id"]}" method="post">' + "".join(
            f'<input type="hidden" name="{key}" value="{escape(value)}">'
            for key, value in fields.items()
        )
        if job["focus"]:
            text += f'<p style="overflow-wrap:anywhere"><b>Oppgave</b> · {escape(job["focus"])}</p>'
        text += "<small>Hvor nyttig var svaret? 1 ubrukelig · 2 mye omarbeiding · 3 noe omarbeiding · 4 små justeringer · 5 klart til bruk</small><br>"
        for score in range(1, 6):
            text += f'<button name="preference" aria-pressed="{str(score == job["rating"]).lower()}" value="rate/{job["id"]}/{score}">{score}{" ✓" if score == job["rating"] else ""}</button>'
        if job["rating"] is not None:
            text += f'<button name="preference" value="rate/{job["id"]}/clear">Fjern vurdering</button>'
        text += "</form>"
    return text


POLICY = """<p>Automatisk valg ser på oppgavetekst, rolle og tilgjengelige abonnementer. Risiko, sikkerhet og lansering krever high. Arkitekt, principal og database krever minst medium, bortsett fra små tekstendringer.</p>
<p>Vi bruker minst tre sammenlignbare forsøk fra samme testoppgave. Kravene er minst 95 poeng i snitt, minst to av tre svar med 100 poeng og høyst to poeng bak beste kvalifiserte alternativ. Uten grunnlag brukes rolleprofilen eller et tilgjengelig alternativ innenfor nivåkravet.</p>
<p>Kvalitet teller 45 %, stabilitet 25 %, tid 15 % og estimert USD per fulltreff 15 %. Stabilitet kombinerer andel fulltreff og lite poengspenn. Tid og pris måles mot raskeste og billigste kvalifiserte valg. Testbiblioteket bruker syntetiske oppgaver. Faktisk tidsbruk og kostnad kan avvike. Fast og betalt API velges aldri automatisk i denne modusen.</p>
<p><b>Prosjekterfaring</b> bygger på dine vurderinger av enkeltoppdrag med samme prosjekt, rolle, oppgavetype og risiko. Vi bruker de 20 siste ulike vurderte oppdragene per modellversjon og nivå i løpet av 90 dager. Vurdering 4 eller 5 betyr nyttig. Kostnad per nyttig svar inkluderer også forsøk med lavere vurdering.</p>
<p>Etter tre oppdrag nedprioriteres valg med snitt under 4 eller færre enn to tredeler nyttige svar. Testenes kvalitetskrav og minste nivå gjelder fortsatt. Vi kan erstatte rolleprofilen med et godt vurdert valg. For å bytte ut en testvinner trenger vi også nok erfaring med den. Blant valg med komplett tid og pris og høyst 0,25 under beste nyttesnitt bruker vi samme vekter som for testene, med nytte i stedet for testpoeng.</p>"""


def preview(decision):
    content = f"<h2>{escape(decision.model.title())} · {escape(decision.level)}</h2><p>{escape(decision.reason)}</p>"
    if decision.history:
        items = "".join(
            f"<li>{escape(x.model.title())} · {escape(x.level)} · {x.average:.2f}/5 · {x.useful}/{x.n} nyttige · {x.status}</li>"
            for x in decision.history
        )
        content += f"<b>Prosjekterfaring blant aktuelle valg</b><ul>{items}</ul>"
    else:
        content += "<p>Ingen vurderte enkeltoppdrag passer til dette valget ennå.</p>"
    if decision.ranking:
        source = "prosjekterfaring" if decision.learned else "testbibliotek"
        success = "Nyttige" if decision.learned else "Full pott"
        rows = []
        for value, c in decision.ranking:
            rows.append(f"""<tr><th>{escape(c.model.title())} · {escape(c.level)}</th>
            <td>{value:.2f}</td><td>{c.quality:.2f}</td><td>{c.spread:.2f}</td>
            <td>{c.perfect}/{c.n}</td><td>{c.seconds:.1f}</td><td>{model_costs.usd(c.per_success)}</td></tr>""")
        content += f"""<div style="overflow:auto"><table><caption>Kvalifiserte alternativer · {source}</caption>
        <thead><tr><th>Modell · nivå</th><th>Valgpoeng</th><th>Kvalitet</th><th>Spenn</th>
        <th>{success}</th><th>Sekunder</th><th>USD/{"nyttig" if decision.learned else "vellykket"}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>"""
    return content


def learning_panel(db, csrf, recent_ids):
    jobs = learning.jobs(db)
    recent = list(islice(jobs, 12))
    cards = []
    for project, task, item in learning.profiles(chain(recent, jobs), task_for):
        risk = " · risiko" if task.risk else ""
        seconds = "–" if not item.seconds else f"{item.seconds:.1f} s"
        cards.append(f"""<div>
        <b>{item.model.title()} · {item.level}</b>　<small>{item.status}</small><br>
        {escape(project)} · {escape(task.role)}<br>
        <small>{escape(task.name)}{risk}</small>
        <p><b>{item.average:.2f}/5</b> i snitt · {item.useful}/{item.n} nyttige<br>
        {seconds} i snitt · USD {model_costs.usd(item.per_success)} per nyttig svar</p></div>""")
    if not cards:
        cards.append(
            "<div>Velg automatisk eller en fast modell. Åpne det ferdige oppdraget og gi svaret en karakter for å starte læringen.</div>"
        )
    reviews = []
    for job in recent:
        title = escape(
            f"#{job['id']} · {job['project']} · {job['mode']} · {job['model'].title()} {job['effort']}"
        )
        title += f" · {job['rating']}/5" if job["rating"] else " · Vurder svar"
        if job["id"] in recent_ids:
            reviews.append(f'<p><a href="#job-{job["id"]}">{title}</a></p>')
        else:
            row = db.execute(
                "SELECT * FROM codex_jobs WHERE id=?", (job["id"],)
            ).fetchone()
            reviews.append(f"""<details><summary>{title}</summary><div id="job-{job["id"]}">{details(row, csrf)}</div>
            <p style="white-space:pre-wrap;overflow-wrap:anywhere">{escape(row["result"] or "")}</p></details>""")
    pending = sum(job["rating"] is None for job in recent)
    status = (
        f"{pending} av {len(recent)} nylige svar venter på vurdering"
        if recent
        else "Ingen enkeltoppdrag ennå"
    )
    return f"""<details id="model-learning"><summary>Læring fra oppdrag · {status}</summary>
    <style>
    #model-learning .profiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:10px}}
    #model-learning .profiles div{{border:1px solid #bdd3cd;border-radius:8px;padding:12px}}
    #model-learning .profiles p{{margin:8px 0 0}}
    #model-learning a{{color:#09594d}}
    </style>
    <p>4 og 5 teller som nyttige svar. Etter tre ulike oppdrag med samme rolle og oppgavetype i prosjektet kan valget endres. Du kan endre eller fjerne karakteren.</p>
    <div class="profiles">{"".join(cards)}</div><p><small>Siste 90 dager · opptil 20 per kombinasjon. Kun vanlige enkeltoppdrag med kjent modellversjon og nivå. Tester, sammenligninger og Fast holdes utenfor.</small></p>
    {"<b>Nylige oppdrag</b>" if reviews else ""}{"".join(reviews)}</details>"""


def panel(db, csrf, projects, roles, recent_ids=()):
    catalog = available(db)
    options = []
    if option := automatic_option(catalog):
        options.append(option)
    for key, name in (
        ("profile", "Rolleprofil"),
        ("history", "Historikk med rolleprofil som reserve"),
        ("review", "Uavhengig dobbeltvurdering"),
        ("compare", "Sammenlign alle tre"),
        ("opus", "Opus 5.6"),
        ("fable", "Fable 5.2"),
        ("astra", "GPT-6.3 Astra"),
        ("astra-fast", "Astra Fast · økt kvotebruk"),
    ):
        levels = catalog.get(key.removesuffix("-fast"), [])
        if key == "astra-fast" and "fast" not in levels:
            continue
        if key in ("profile", "history", "review", "compare"):
            if not all(catalog.get(k) for k in MODELS):
                continue
            levels = [x for x in LEVELS if all(x in catalog[k] for k in MODELS)]
        if not levels:
            continue
        items = "".join(
            f'<option value="model/{key}/{level}">{name} · {label}</option>'
            for level, label in [
                ("auto", "etter oppgave og rolle"),
                *((x, x) for x in LEVELS if x in levels),
            ]
        )
        options.append(f'<optgroup label="{name}">{items}</optgroup>')
    rows = []
    totals = summary(db)
    for row in totals:
        cost = model_costs.usd(row["estimated_usd"])
        average = model_costs.usd(
            row["estimated_usd"] / row["jobs"]
            if row["estimated_usd"] is not None
            else None
        )
        score = f"{row['rating']:.1f}/5 ({row['votes']})" if row["votes"] else "–"
        rows.append(
            f"<tr><th>{escape(row['version'])}</th><td>{row['jobs']}</td><td>{number(row['incoming'])}</td><td>{number(row['cached'])}</td><td>{number(row['outgoing'])}</td><td>{number(row['incoming'] + row['outgoing']) if row['outgoing'] is not None else '–'}</td><td>{row['priced']}/{row['jobs']}</td><td>{cost}</td><td>{average}</td><td>{score}</td></tr>"
        )
    if totals:

        def total(field):
            return (
                sum(r[field] for r in totals)
                if all(r[field] is not None for r in totals)
                else None
            )

        incoming, outgoing = total("incoming"), total("outgoing")
        combined = incoming + outgoing if outgoing is not None else None
        estimated = total("estimated_usd")
        average = model_costs.usd(
            estimated / total("jobs") if estimated is not None else None
        )
        rows.append(
            f"<tr><th>Totalt</th><td>{total('jobs')}</td><td>{number(incoming)}</td><td>{number(total('cached'))}</td><td>{number(outgoing)}</td><td>{number(combined)}</td><td>{total('priced')}/{total('jobs')}</td><td>{model_costs.usd(estimated)}</td><td>{average}</td><td></td></tr>"
        )
    status = " · ".join(
        f"{key.title()} {'tilgjengelig' if catalog.get(key) else 'ukjent'}"
        for key in MODELS
    )
    rate_rows = []
    for day, card in sorted(model_costs.CARDS.items(), reverse=True):
        for name, rate in card.items():
            rate_rows.append(
                f"<tr><th>{escape(name)}</th><td>{day}</td><td>{rate.ordinary}</td><td>{rate.cached}</td><td>{rate.write} ({rate.retention})</td><td>{rate.output}</td></tr>"
            )
    return f"""<details id="models"><summary><b>Modellvalg og forbruk</b> · {len(catalog)} modeller</summary>
    <style>#models td,#models th{{padding:.35rem .55rem}}#models th:first-child{{text-align:left}}#models table:has(caption) tbody tr:last-child{{font-weight:600;background:#e8f4ef}}</style><p>{status}</p>
    <form method="post" action="/owner">
    <input type="hidden" name="csrf" value="{escape(csrf)}"><input type="hidden" name="kind" value="codex">
    <select aria-label="Prosjekt" name="project">{projects}</select>
    <select aria-label="Fagrolle" name="mode">{roles}</select>
    <select aria-label="Modell og nivå" name="preference">{"".join(options)}</select>
    <textarea name="focus" aria-label="Oppgavetekst" placeholder="Beskriv oppgaven og ta med nødvendig grunnlag" maxlength="500" required></textarea>
    <button {"disabled" if not options else ""}>Start vurdering</button>
    </form>
    {preview_form(csrf, projects, roles)}
    {learning_panel(db, csrf, recent_ids)}
    <details><summary>Hvordan velges modell og nivå?</summary>{POLICY}</details>
    <p>Automatisk velger Claude eller Codex. Med fast modell og automatisk nivå bruker vi først risiko i teksten, deretter fagrollen. Fast bestilles bare ved eksplisitt valg. Dobbeltvurdering og sammenligning sender kun prosjekt, rolle og oppgavetekst til begge leverandører. Det gir to eller tre kjøringer uten tidligere svar.</p>
    <div style="overflow:auto"><table style="width:100%;text-align:right;white-space:nowrap"><caption>Alle målte oppdrag · hele installasjonen</caption>
    <thead><tr><th>Modell</th><th>Antall</th><th>Inn</th><th>Herav cache</th><th>Ut</th><th>Sum</th><th>Priset</th><th>USD totalt</th><th>USD/oppdrag</th><th>Nytte</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></div>
    <small>Cache er inkludert i inn. USD er beregnet med API-priser. Faktisk betaling og gjenværende abonnementskvote er ukjent. Strek betyr at minst ett estimat mangler. Historikk krever minst tre komplette sammenligninger med eierens vurdering per modell, rolle, nivå og prosjekt.</small>
    <details><summary>Prishistorikk · USD per million tokens</summary>
    <div style="overflow:auto"><table style="width:100%;text-align:right;white-space:nowrap"><thead>
    <tr><th>Modell</th><th>Fra UTC</th><th>Vanlig inn</th><th>Cachetreff</th><th>Skriving (antatt varighet)</th><th>Ut</th></tr>
    </thead><tbody>{"".join(rate_rows)}</tbody></table></div>
    <small>Vi bruker prisene på startdatoen. Cachetreff og skriving trekkes fra ordinær input. Resonnering er inkludert i output. For Astra gjelder /long ved over 272 000 tokens inn i ett oppdrag. Fast dobler prisene. <a href="https://developers.openai.com/api/docs/models/gpt-6.3-astra">OpenAI</a> · <a href="https://platform.claude.com/docs/en/about-claude/pricing">Anthropic</a></small></details>
    </details>"""
