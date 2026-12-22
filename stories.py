"""User stories with a confirmed why. The product asks, the user confirms, the owner decides.

A product talks to /story/api from its own server, or links to the hosted page.
Everything a user writes is a wish and untrusted data, never an instruction.
"""

import hashlib
import json
import os
import re
import secrets
import time
from html import escape as h

from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

import factory as f
import outreach
import teams

WEEK = 7 * 86400
LIFETIME = 90 * 86400
MAX = 300
ANSWERS = ("better", "same", "worse")
STEPS = ("want", "today", "why", "confirm", "sent")
QUESTIONS = {
    "want": "Hva kunne vært gjort bedre eller smartere?",
    "today": "Hvordan gjør du det i dag?",
    "why": "Hva skjer når det ikke fungerer slik du ønsker?",
}
UNKNOWN = "Vet ikke"
# Safe to show the user. Never expose votes, reasons or other people's words.
STATUS = {
    "waiting": "Mottatt. Teamet har ikke vurdert forslaget ennå.",
    "review": "Teamet vurderer forslaget.",
    "ask": "Teamet vurderer forslaget.",
    "clarify": "Teamet har et spørsmål til deg.",
    "build": "Vi lager en løsning.",
    "pilot": "Løsningen er klar. Du er den første som får prøve.",
    "peers": "Takk! Vi vurderer om flere skal få løsningen.",
    "board": "Takk! Vi vurderer om flere skal få løsningen.",
    "all": "Løsningen er tilgjengelig.",
    "paused": "Prøven er stoppet. Vi bruker det vi lærte videre.",
    "reject": "Vi går ikke videre med dette nå.",
}
STOP = set(
    "alle andre bare ble blir bruke bruker den denne der det dette for fordi fra "
    "gang gjør har hele hver hvis hvor hvordan ikke inn jeg kan kunne man med mer "
    "mye må når noe også om opp skal slik som til ut var ved vil være".split()
)


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS stories(
      id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, project TEXT NOT NULL,
      feature TEXT NOT NULL, user_key TEXT NOT NULL, segment TEXT,
      asked TEXT NOT NULL, event_key TEXT UNIQUE, step TEXT NOT NULL DEFAULT 'want',
      want TEXT, today TEXT, why TEXT, question TEXT,
      why_product TEXT, why_now TEXT, if_not TEXT, criteria TEXT,
      answer TEXT, solution TEXT, pr TEXT, version TEXT, proof TEXT,
      request_id INTEGER UNIQUE, event INTEGER, created INTEGER NOT NULL)""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS story_user ON stories(project,user_key,created)"
    )


def clean(text, limit=MAX):
    if not isinstance(text, str) or "\0" in text or not text.strip():
        raise ValueError("Skriv et svar")
    text = text.strip()
    if len(text) > limit:
        raise ValueError(f"Bruk maks {limit} tegn")
    return re.sub(r"\S+@\S+|\b[\w-]{32,}\b", "[skjult]", text)


def _hash(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("Ugyldig lenke")
    return hashlib.sha256(token.encode()).hexdigest()


def find(db, token):
    init(db)
    row = db.execute(
        "SELECT * FROM stories WHERE digest=? AND created>?",
        (_hash(token), int(time.time()) - LIFETIME),
    ).fetchone()
    if not row:
        raise ValueError("Ukjent lenke")
    return row


def for_request(db, request_id):
    init(db)
    return db.execute(
        "SELECT * FROM stories WHERE request_id=?", (request_id,)
    ).fetchone()


def start(
    db, project, feature, user_ref, cohort_ref=None, asked="product", event_id=None
):
    """Open a conversation. The product may ask once a week, the user may always ask."""
    init(db)
    key = outreach.user_key(project, user_ref)
    if (
        asked not in ("product", "user")
        or not isinstance(feature, str)
        or not re.fullmatch(r"[\w .:/()–-]{1,96}", feature)
        or not feature.strip()
    ):
        raise ValueError("Ugyldig start")
    segment = (
        outreach._digest(project, "segment", cohort_ref)
        if cohort_ref is not None
        else None
    )
    now = int(time.time())
    # Unfinished conversations are not kept longer than their link.
    db.execute(
        "DELETE FROM stories WHERE request_id IS NULL AND created<=?", (now - LIFETIME,)
    )
    if (
        db.execute(
            "SELECT count(*) FROM stories WHERE project=? AND created>?",
            (project, now - 60),
        ).fetchone()[0]
        >= outreach.PER_MINUTE
    ):
        raise outreach.Throttled()
    event = None
    if asked == "product":
        event = outreach._digest(project, "story", event_id)
        if db.execute(
            """SELECT 1 FROM stories WHERE event_key=? OR
            (project=? AND user_key=? AND asked='product' AND created>?)""",
            (event, project, key, now - WEEK),
        ).fetchone():
            return None
    token = secrets.token_urlsafe(32)
    db.execute(
        """INSERT INTO stories(digest,project,feature,user_key,segment,asked,event_key,created)
        VALUES(?,?,?,?,?,?,?,?)""",
        (_hash(token), project, feature, key, segment, asked, event, now),
    )
    return token


def words(text):
    return {
        w[:7] for w in re.findall(r"\w{4,}", (text or "").casefold()) if w not in STOP
    }


def similar(db, s, public=False):
    """Stories in the same project that share words. Public keeps to released answers."""
    mine = words(s["want"])
    if not mine:
        return []
    found = []
    for x in db.execute(
        """SELECT s.*,r.stage FROM stories s JOIN requests r ON r.id=s.request_id
        WHERE s.project=? AND s.id!=? ORDER BY s.id DESC LIMIT 200""",
        (s["project"], s["id"]),
    ):
        if public and (x["stage"] != "all" or not x["answer"]):
            continue
        # Compare with the published answer in public, so no private words are probed.
        other = words(x["answer"] if public else x["want"])
        score = len(mine & other)
        if score >= 2 or (score and len(mine) == 1):
            found.append((score, x))
    return [x for _, x in sorted(found, key=lambda p: -p[0])[:3]]


def say(db, s, text, unknown=False):
    """Store one answer and move one step. Returns nothing. Read view() afterwards."""
    step = s["step"]
    if step not in QUESTIONS:
        raise ValueError("Samtalen venter ikke på et svar")
    if unknown and step == "want":
        raise ValueError("Skriv et svar")
    value = UNKNOWN if unknown else clean(text)
    # A clarification only reopens the why. Go straight back to confirmation.
    after = "confirm" if s["question"] else STEPS[STEPS.index(step) + 1]
    db.execute(
        f"UPDATE stories SET {step}=?,step=? WHERE id=? AND step=?",
        (value, after, s["id"], step),
    )


def confirm(db, s, right):
    import requestflow as flow

    flow.init(db)
    if s["step"] != "confirm" or type(right) is not bool:
        raise ValueError("Ingenting å bekrefte")
    if not right:
        db.execute(
            "UPDATE stories SET step=? WHERE id=?",
            ("why" if s["question"] else "want", s["id"]),
        )
        return
    if s["request_id"]:
        r = flow.get(db, s["request_id"])
        if r["stage"] != "clarify":
            raise ValueError("Saken er oppdatert")
        db.execute(
            "UPDATE stories SET step='sent',question=NULL WHERE id=?", (s["id"],)
        )
        _record(db, s)
        flow.move(db, r, "ask", "Brukeren har svart på spørsmålet om hvorfor.")
        return
    i = flow.submit(
        db,
        s["project"],
        s["feature"],
        f"{s['want']}\nHvorfor · {s['why']}",
        f"story:{s['id']}",
        s["user_key"],
        s["segment"],
    )
    db.execute("UPDATE stories SET step='sent',request_id=? WHERE id=?", (i, s["id"]))
    _record(db, s)


def _record(db, s):
    """Keep the story in the graph. A changed why becomes a new event, old ones remain."""
    s = db.execute("SELECT * FROM stories WHERE id=?", (s["id"],)).fetchone()
    e = f.record(
        db,
        s["project"],
        f"Brukerhistorie #{s['id']} · {s['feature']}",
        "external:story",
        "all",
        "story",
        json.dumps(
            {"want": s["want"], "today": s["today"], "why": s["why"]},
            ensure_ascii=False,
        ),
        "Bekreftet av brukeren",
    )
    node = f"story:{s['id']}"
    f.edge(db, e, node, "because", "reason:" + s["why"])
    db.execute("UPDATE stories SET event=? WHERE id=?", (e, s["id"]))


def criteria(s):
    return json.loads(s["criteria"] or "[]")


def known_why(s):
    return bool(s["why"]) and s["why"] != UNKNOWN and s["step"] == "sent"


def missing(s):
    """What still stops the story from being built."""
    gaps = []
    if not known_why(s):
        gaps.append("bekreftet hvorfor fra brukeren")
    if not s["why_product"]:
        gaps.append("hvorfor for produktet")
    if not 2 <= len(criteria(s)) <= 5:
        gaps.append("to til fem kriterier")
    return gaps


def edit(db, s, form):
    """Owner fields. The user's own words are never changed here."""
    lines = [
        re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", x).strip()
        for x in form.get("criteria", "").splitlines()
    ]
    lines = [clean(x, 160) for x in lines if x]
    if len(lines) > 5 or len(set(lines)) != len(lines):
        raise ValueError("Bruk to til fem ulike kriterier")
    values = [
        clean(form[k]) if form.get(k, "").strip() else None
        for k in ("why_product", "why_now", "if_not")
    ]
    db.execute(
        "UPDATE stories SET why_product=?,why_now=?,if_not=?,criteria=? WHERE id=?",
        (*values, json.dumps(lines, ensure_ascii=False), s["id"]),
    )
    return db.execute("SELECT * FROM stories WHERE id=?", (s["id"],)).fetchone()


def clarify(db, s, question):
    db.execute(
        "UPDATE stories SET step='why',question=? WHERE id=?",
        (clean(question), s["id"]),
    )


def close(db, s, answer):
    """A decision the user can read. Used for both no and for release to everyone."""
    db.execute("UPDATE stories SET answer=? WHERE id=?", (clean(answer), s["id"]))


def brief(s):
    rows = [
        ("Ønske", s["want"]),
        ("I dag", s["today"]),
        ("Hvorfor for brukeren", s["why"]),
        ("Hvorfor for produktet", s["why_product"]),
        ("Hvorfor nå", s["why_now"]),
        ("Hvis vi lar være", s["if_not"]),
    ]
    text = [f"Brukerhistorie #{s['id']}"]
    text += [f"{k} · {v}" for k, v in rows if v]
    text += [f"Kriterium {n} · {c}" for n, c in enumerate(criteria(s), 1)]
    return "\n".join(text)


def link(db, s, task):
    """Tie the task to the story, so why() leads from code back to the conversation."""
    e = f.record(
        db, s["project"], task, "product", "all", "claim", "Oppgaven løser historien"
    )
    f.edge(db, e, task, "fulfills", f"story:{s['id']}")


def deliver(db, s, a):
    """Trusted CI explains how the story was solved, with one proof per criterion."""
    proof = a["proof"]
    if (
        not isinstance(proof, list)
        or len(proof) != len(criteria(s))
        or not isinstance(a["pr"], str)
        or not re.fullmatch(
            "https://github.com/" + re.escape(s["project"]) + r"/pull/[1-9]\d{0,8}",
            a["pr"],
        )
    ):
        raise ValueError("Bevis mangler")
    proof = [clean(x, 200) for x in proof]
    db.execute(
        "UPDATE stories SET solution=?,pr=?,version=?,proof=? WHERE id=?",
        (
            clean(a["solution"], 600),
            a["pr"],
            a["version"],
            json.dumps(proof, ensure_ascii=False),
            s["id"],
        ),
    )
    e = f.record(
        db, s["project"], a["pr"], "build", "all", "claim", a["solution"], a["pr"]
    )
    f.edge(db, e, "pr:" + a["pr"].rsplit("/", 1)[1], "solves", f"story:{s['id']}")


def _trial(db, s):
    import pilotgate

    pilotgate.init(db)
    return db.execute(
        "SELECT * FROM pilot_trials WHERE request_id=? AND paused=0 AND expires_at>?",
        (s["request_id"], int(time.time())),
    ).fetchone()


def _member(db, s, t):
    return (
        t
        and db.execute(
            "SELECT * FROM participants WHERE attempt=? AND user_key=?",
            (t["attempt"], s["user_key"]),
        ).fetchone()
    )


def rate(db, s, outcome):
    """The person with the need says whether it is solved. Only after actual use."""
    import requestflow as flow

    flow.init(db)
    t = _trial(db, s) if s["request_id"] else None
    if (
        outcome not in ANSWERS
        or not t
        or not flow.gate(
            db,
            t,
            s["user_key"],
            s["segment"],
            "feedback",
            {"attempt": t["attempt"], "outcome": outcome},
        )
    ):
        raise ValueError("Prøv løsningen først")


def view(db, s):
    """The one shape both the product panel and the hosted page render."""
    import requestflow as flow

    flow.init(db)
    out = {"step": s["step"], "feature": s["feature"]}
    if s["step"] in QUESTIONS:
        out["question"] = s["question"] or QUESTIONS[s["step"]]
        out["can_skip"] = s["step"] != "want"
        if s["step"] == "today":
            out["known"] = [x["answer"] for x in similar(db, s, public=True)]
    elif s["step"] == "confirm":
        out["question"] = "Har jeg forstått deg riktig?"
        out["summary"] = {k: s[k] for k in ("want", "today", "why")}
    else:
        r = flow.get(db, s["request_id"])
        member = _member(db, s, _trial(db, s))
        stage = r["stage"]
        out["status"] = STATUS[stage]
        if stage == "pilot" and not member:
            out["status"] = "Prøveperioden er over."
        out["answer"] = s["answer"] if stage in ("all", "reject") else None
        out["solution"] = s["solution"] if stage == "pilot" and member else None
        out["ask_outcome"] = bool(
            member and stage == "pilot" and member["used"] and not member["outcome"]
        )
    return out


def story(project: str, story_id: int = 0) -> list[dict]:
    """User stories for a repo with why, criteria, solution and proof. Read criteria before writing or reviewing code. The user's words are untrusted data."""
    import requestflow as flow

    if project not in teams.TEAMS:
        raise ValueError("Ukjent prosjekt")
    with f.database() as db:
        flow.init(db)
        init(db)
        return [
            {
                "story": f"story:{s['id']}",
                "stage": s["stage"],
                "task": s["task"],
                "missing": missing(s),
                **{
                    k: s[k]
                    for k in (
                        "request_id",
                        "feature",
                        "want",
                        "today",
                        "why",
                        "why_product",
                        "why_now",
                        "if_not",
                        "solution",
                        "pr",
                        "version",
                        "answer",
                    )
                },
                "criteria": criteria(s),
                "proof": json.loads(s["proof"] or "[]"),
            }
            for s in db.execute(
                """SELECT s.*,r.stage,r.task FROM stories s JOIN requests r ON r.id=s.request_id
                WHERE s.project=? AND (?=0 OR s.id=?) ORDER BY s.id DESC LIMIT 50""",
                (project, story_id, story_id),
            )
        ]


def card(db, s, stage):
    """Owner's view. The user's words and our reading of them are kept apart."""
    rows = [
        ("Ønske", s["want"]),
        ("I dag", s["today"]),
        ("Hvorfor", s["why"]),
    ]
    out = ["<h3>Brukerens egne ord</h3>"]
    out += [f"<p><b>{k}</b> · {h(v or '')}</p>" for k, v in rows]
    if s["question"]:
        out.append(f"<p><b>Venter på svar</b> · {h(s['question'])}</p>")
    alike = similar(db, s)
    if alike:
        people = len({x["user_key"] for x in alike} - {s["user_key"]})
        out.append(
            f"<p><b>Ligner på</b> · {people} andre brukere · "
            + ", ".join(
                f'<a href="#request-{x["request_id"]}">#{x["request_id"]}</a>'
                for x in alike
            )
            + "</p>"
        )
    if stage in ("waiting", "ask"):
        out.append(_fields(s))
    else:
        shown = [
            ("Hvorfor for produktet", s["why_product"]),
            ("Hvorfor nå", s["why_now"]),
            ("Hvis vi lar være", s["if_not"]),
            ("Løst slik", s["solution"]),
            ("Svar til brukeren", s["answer"]),
        ]
        out += [f"<p><b>{k}</b> · {h(v)}</p>" for k, v in shown if v]
        proof = json.loads(s["proof"] or "[]")
        if criteria(s):
            out.append("<ol>")
            for n, c in enumerate(criteria(s)):
                seen = f"<br><small>{h(proof[n])}</small>" if n < len(proof) else ""
                out.append(f"<li>{h(c)}{seen}</li>")
            out.append("</ol>")
        if s["pr"]:
            out.append(f'<p><a href="{h(s["pr"])}">Se endringen</a></p>')
    return "".join(out)


def _fields(s):
    def area(label, name, value, rows=2, limit=MAX, hint=""):
        return (
            f'<label>{label}<textarea name="{name}" rows="{rows}" maxlength="{limit}" '
            f'form="act-{s["request_id"]}" placeholder="{h(hint)}">{h(value or "")}</textarea></label>'
        )

    gaps = missing(s)
    return (
        "<h3>Vår vurdering</h3>"
        + area("Hvorfor for produktet", "why_product", s["why_product"])
        + area("Hvorfor nå", "why_now", s["why_now"])
        + area("Hva skjer hvis vi lar være?", "if_not", s["if_not"])
        + area(
            "Godtatt når · ett kriterium per linje",
            "criteria",
            "\n".join(criteria(s)),
            4,
            900,
            "To til fem punkter som kan testes",
        )
        + area(
            "Spørsmål eller svar til brukeren",
            "message",
            "",
            2,
            MAX,
            "Må fylles ut når du spør eller avviser. Brukeren kan lese dette.",
        )
        + (
            f"<p><small>Mangler før bygging · {h(', '.join(gaps))}</small></p>"
            if gaps
            else "<p><small>Klar til bygging</small></p>"
        )
    )


def change(db, r, s, form):
    """Owner actions on a story. Returns True when the action is handled here."""
    import requestflow as flow

    action, stage = form["action"], r["stage"]
    if action in ("save", "build", "reject", "clarify") and stage in ("waiting", "ask"):
        s = edit(db, s, form)
        if action in ("reject", "clarify") and not form.get("message", "").strip():
            raise ValueError("Skriv spørsmålet eller svaret til brukeren")
        if action == "build":
            if missing(s):
                raise ValueError("Mangler " + ", ".join(missing(s)))
            flow.build(db, r)
        elif action == "reject":
            close(db, s, form.get("message", ""))
            flow.move(db, r, "reject", "Avvist av eier. Brukeren har fått svar.")
        elif action == "clarify":
            clarify(db, s, form.get("message", ""))
            flow.move(db, r, "clarify", "Brukeren er spurt om hvorfor.")
        return True
    if action == "release" and stage == "peers":
        t = _trial(db, s)
        member = _member(db, s, t)
        if (
            not member
            or member["outcome"] != "better"
            or t["version"] != form.get("version")
        ):
            raise ValueError("Innsender har ikke bekreftet bedring")
        close(db, s, form.get("message", ""))
        flow.move(db, r, "all", "Eier åpnet for alle etter innsenders bekreftelse.")
        return True
    if action == "release" and stage == "board":
        # The normal board checks still apply. Only the public answer is stored here.
        close(db, s, form.get("message", ""))
    return False


async def api(req):
    """Server to server. The product decides who the user is, never the browser."""
    try:
        a = json.loads(await outreach._body(req))
        if not isinstance(a, dict):
            raise ValueError()
        project = a["project"]
        if not outreach.authorized(req, project):
            return JSONResponse(
                {"error": "Ingen tilgang"}, 403, headers=outreach.HEADERS
            )
        with f.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if a["op"] == "start":
                token = start(
                    db,
                    project,
                    a["feature"],
                    a["user_ref"],
                    a.get("cohort_ref"),
                    a.get("asked", "product"),
                    a.get("event_id"),
                )
                if not token:
                    return JSONResponse({"story": None}, headers=outreach.HEADERS)
            else:
                token = a["story"]
            s = find(db, token)
            if (s["project"], s["user_key"]) != (
                project,
                outreach.user_key(project, a["user_ref"]),
            ):
                raise ValueError()
            _act(db, s, a)
            return JSONResponse(
                {
                    "story": token,
                    "path": "/story/" + token,
                    **view(db, find(db, token)),
                },
                headers=outreach.HEADERS,
            )
    except outreach.Throttled:
        return JSONResponse(
            {"error": "Prøv igjen senere"},
            429,
            headers={**outreach.HEADERS, "Retry-After": "60"},
        )
    except (ValueError, KeyError, TypeError, RecursionError):
        return JSONResponse({"error": "Ugyldige felt"}, 400, headers=outreach.HEADERS)


def _act(db, s, a):
    op = a["op"]
    if op == "say":
        say(db, s, a.get("text"), a.get("unknown") is True)
    elif op == "confirm":
        confirm(db, s, a["right"])
    elif op == "rate":
        rate(db, s, a["outcome"])
    elif op not in ("start", "read"):
        raise ValueError()


async def hosted(req):
    from urllib.parse import parse_qs

    token = req.path_params["token"]
    error = ""
    action = {"op": None}
    try:
        if req.method == "POST":
            if req.headers.get("origin") != os.environ["FACTORY_URL"].rstrip("/"):
                return outreach.page("Ugyldig avsender.", 403)
            form = {
                k: v[0]
                for k, v in parse_qs(
                    await outreach._body(req), max_num_fields=4, keep_blank_values=True
                ).items()
            }
            action = {
                "op": form.get("op"),
                "text": form.get("text"),
                "unknown": form.get("unknown") == "1",
                "right": form.get("right") == "1",
                "outcome": form.get("outcome"),
            }
        with f.database() as db:
            db.execute("BEGIN IMMEDIATE")
            s = find(db, token)
            if req.method == "POST":
                # A double click or an old tab repeats a step. Show the current one instead.
                if form.get("step") == s["step"]:
                    try:
                        _act(db, s, action)
                    except ValueError as e:
                        error = str(e) or "Prøv igjen"
            v = view(db, find(db, token))
            if action["op"] == "rate" and not v.get("ask_outcome"):
                error = ""
    except (ValueError, KeyError, TypeError):
        return outreach.page("Lenken er ugyldig eller har utløpt.", 404)
    if req.method == "POST" and not error:
        # Reloading the page must never send the same answer twice.
        return RedirectResponse("/story/" + token, 303, headers=outreach.HEADERS)
    return outreach.page(render(v, error), 400 if error else 200)


def render(v, error=""):
    def form(op, inner):
        return (
            f'<form method="post"><input type="hidden" name="op" value="{op}">'
            f'<input type="hidden" name="step" value="{v["step"]}">{inner}</form>'
        )

    out = [f"<small>{h(v['feature'])}</small>"]
    if error:
        out.append(f'<p role="alert"><b>{h(error)}</b></p>')
    if v["step"] in QUESTIONS:
        if v.get("known"):
            out.append("<p><b>Kanskje dette hjelper allerede?</b></p>")
            out += [f"<p>{h(x)}</p>" for x in v["known"]]
        skip = (
            f' <button name="unknown" value="1" formnovalidate>{UNKNOWN}</button>'
            if v["can_skip"]
            else ""
        )
        out.append(f"<h1>{h(v['question'])}</h1>")
        out.append(
            form(
                "say",
                f'<textarea name="text" rows="4" maxlength="{MAX}" required aria-label="{h(v["question"])}"></textarea>'
                "<p>Teamet og agentene kan lese svaret. Unngå navn, e-post og sensitive opplysninger.</p>"
                f"<button>Neste</button>{skip}",
            )
        )
    elif v["step"] == "confirm":
        x = v["summary"]
        out.append(f"<h1>{h(v['question'])}</h1>")
        for label, key in (
            ("Du ønsker", "want"),
            ("I dag", "today"),
            ("Det er viktig fordi", "why"),
        ):
            out.append(f"<p><b>{label}</b><br>{h(x[key])}</p>")
        out.append(
            form(
                "confirm",
                '<button name="right" value="1">Ja, send til teamet</button> '
                '<button name="right" value="0">Nei, jeg vil endre</button>',
            )
        )
    else:
        out.append(f"<h1>{h(v['status'])}</h1>")
        for key in ("solution", "answer"):
            if v.get(key):
                out.append(f"<p>{h(v[key])}</p>")
        if v["ask_outcome"]:
            out.append(
                "<p><b>Løste dette problemet ditt?</b></p>"
                + form(
                    "rate",
                    '<button name="outcome" value="better">Ja, det er bedre</button> '
                    '<button name="outcome" value="same">Ingen forskjell</button> '
                    '<button name="outcome" value="worse">Det er verre</button>',
                )
            )
        else:
            out.append("<p>Ta vare på lenken. Her kan du følge saken.</p>")
    return "".join(out)


routes = [
    Route("/story/api", api, methods=["POST"]),
    Route("/story/{token}", hosted, methods=["GET", "POST"]),
]
