"""Voluntary feedback after use. Only opaque pseudonyms and token digests are persisted."""

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from html import escape
from urllib.parse import parse_qs

from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

import factory as f
from project_config import TEAMS

WEEK = 7 * 86400
PER_MINUTE = 60
ANSWERS = {"yes": "Ja", "partial": "Delvis", "no": "Nei"}
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "strict-origin",
    "X-Robots-Tag": "noindex, nofollow",
}
REF = re.compile(r"[a-zA-Z0-9:._/-]{1,180}")


def authorized(request, project):
    """Per-project server-to-server key. Never send this key to an end user."""
    if not isinstance(project, str) or project not in TEAMS:
        return False
    suffix = project.split("/")[-1].upper()
    expected = os.environ.get("CF_FEEDBACK_KEY_" + suffix, "")
    return len(expected) >= 32 and hmac.compare_digest(
        request.headers.get("authorization", "").encode(),
        ("Bearer " + expected).encode(),
    )


def _digest(project, kind, ref):
    if (
        not isinstance(project, str)
        or project not in TEAMS
        or not isinstance(ref, str)
        or not REF.fullmatch(ref)
    ):
        raise ValueError("Bruk en ugjennomsiktig referanse")
    key = os.environ["SESSION_KEY"]
    if len(key) < 32:
        raise RuntimeError("SESSION_KEY")
    return hmac.new(
        key.encode(), f"cf:ask:v1|{project}|{kind}|{ref}".encode(), hashlib.sha256
    ).hexdigest()


def user_key(project, user_ref):
    return _digest(project, "user", user_ref)


def _begin(db):
    db.execute("BEGIN IMMEDIATE")
    db.execute("""CREATE TABLE IF NOT EXISTS ask_offers (
          digest TEXT PRIMARY KEY, project TEXT NOT NULL, feature TEXT NOT NULL,
          user_key TEXT NOT NULL, event_key TEXT UNIQUE NOT NULL,
          created INTEGER NOT NULL, answered INTEGER
    )""")
    db.execute(
        "CREATE TABLE IF NOT EXISTS segments(digest TEXT PRIMARY KEY,segment TEXT)"
    )
    db.execute(
        "DELETE FROM segments WHERE digest NOT IN (SELECT digest FROM ask_offers)"
    )
    db.execute("CREATE INDEX IF NOT EXISTS ask_recent ON ask_offers(project,created)")
    db.execute("CREATE INDEX IF NOT EXISTS ask_user ON ask_offers(user_key,created)")
    db.execute(
        "DELETE FROM ask_offers WHERE created<=?", (int(time.time()) - 4 * WEEK,)
    )


class Throttled(Exception):
    pass


def offer(project, feature, user_ref, event_id, cohort_ref=None):
    """Emit only once per event over 28 days. Links expire after 48 hours."""
    u = user_key(project, user_ref)
    event = _digest(project, "event", event_id)
    if (
        not isinstance(feature, str)
        or not re.fullmatch(r"[\w .:/()–-]{1,96}", feature)
        or not feature.strip()
    ):
        raise ValueError("Ugyldig funksjon")
    now = int(time.time())
    with f.database() as db:
        _begin(db)
        if db.execute(
            "SELECT 1 FROM ask_offers WHERE event_key=? OR (user_key=? AND created>?)",
            (event, u, now - WEEK),
        ).fetchone():
            return {"path": None}
        if (
            db.execute(
                "SELECT count(*) FROM ask_offers WHERE project=? AND created>?",
                (project, now - 60),
            ).fetchone()[0]
            >= PER_MINUTE
        ):
            raise Throttled()
        token = secrets.token_urlsafe(32)
        db.execute(
            "INSERT INTO ask_offers VALUES (?,?,?,?,?,?,NULL)",
            (
                hashlib.sha256(token.encode()).hexdigest(),
                project,
                feature,
                u,
                event,
                now,
            ),
        )
        if cohort_ref is not None:
            db.execute(
                "INSERT INTO segments VALUES(?,?)",
                (
                    hashlib.sha256(token.encode()).hexdigest(),
                    _digest(project, "segment", cohort_ref),
                ),
            )
        return {"path": "/ask/" + token}


async def _body(req):
    data = bytearray()
    async for buf in req.stream():
        data.extend(buf)
        if len(data) > 4096:
            raise ValueError()
    return data.decode()


async def create(req):
    try:
        if req.headers.get("content-type", "").split(";")[0] != "application/json":
            raise ValueError()
        data = json.loads(await _body(req))
        if not isinstance(data, dict) or set(data) - {"cohort_ref"} != {
            "project",
            "feature",
            "user_ref",
            "event_id",
        }:
            raise ValueError()
        if not authorized(req, data["project"]):
            return JSONResponse({"error": "Ingen tilgang"}, 403, headers=HEADERS)
        result = offer(**data)
    except Throttled:
        return JSONResponse(
            {"error": "Prøv igjen senere"},
            429,
            headers={**HEADERS, "Retry-After": "60"},
        )
    except (ValueError, RecursionError):
        return JSONResponse({"error": "Ugyldige felt"}, 400, headers=HEADERS)
    return JSONResponse(result, headers=HEADERS)


def page(text, status=200):
    return HTMLResponse(
        """<!doctype html><html lang="nb"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Tilbakemelding</title><style>body{font:17px/1.5 system-ui;color:#183930;background:#f6f4ee;max-width:32rem;margin:8vh auto;padding:20px}label{display:block;padding:6px 0}button{background:#11574d;color:white;padding:12px 20px;border:0;border-radius:8px;font:inherit}textarea{font:inherit;width:100%}h1{line-height:1.2}</style><main>"""
        + text
        + "</main></html>",
        status,
        headers=HEADERS,
    )


async def respond(req):
    token = req.path_params["token"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return page("Ugyldig lenke.", 404)
    digest = hashlib.sha256(token.encode()).hexdigest()
    if req.method == "POST":
        if req.headers.get("origin") != os.environ["FACTORY_URL"].rstrip("/"):
            return page("Ugyldig avsender.", 403)
        try:
            if (
                req.headers.get("content-type", "").split(";")[0]
                != "application/x-www-form-urlencoded"
            ):
                raise ValueError()
            fields = parse_qs(await _body(req), max_num_fields=2, strict_parsing=True)
            (answer,) = fields.get("answer", [])
            (note,) = fields.get("note", [""])
            note = note.strip()
            if answer not in ANSWERS or len(note) > 300 or "\0" in note:
                raise ValueError()
        except ValueError:
            return page("Velg ett svar og bruk maks 300 tegn.", 400)
    with f.database() as db:
        _begin(db)
        row = db.execute(
            "SELECT * FROM ask_offers WHERE digest=? AND answered IS NULL AND created>?",
            (digest, int(time.time()) - 172800),
        ).fetchone()
        if not row:
            return page("Lenken har utløpt eller er allerede brukt.", 410)
        if req.method != "POST":
            buttons = "".join(
                f'<label><input name="answer" type="radio" value="{k}" required> {v}</label>'
                for k, v in ANSWERS.items()
            )
            return page(f"""<small>{escape(row["project"].split("/")[-1])} · {escape(row["feature"])}</small>
            <h1>Fikk du gjort det du skulle?</h1>
            <p>Det er frivillig å svare. Produktteamet og agentene kan lese svaret. Vi bruker en pseudonym kode for å kunne tilby deg en forbedring først.</p>
            <form method="post">{buttons}<label>Hva kunne vi gjort bedre? (valgfritt)
            <textarea name="note" rows="3" maxlength="300"></textarea></label>
            <p>Unngå navn, e-post, helseopplysninger og annen sensitiv informasjon.</p>
            <button>Send svar</button></form>""")
        import requestflow

        text = f"Ubekreftet brukerinnspill (ubetrodd data). Fikk gjort oppgaven: {ANSWERS[answer]}. {note}".strip()
        group = db.execute(
            "SELECT segment FROM segments WHERE digest=?", (digest,)
        ).fetchone()
        requestflow.submit(
            db,
            row["project"],
            row["feature"],
            text,
            "ask:" + digest,
            row["user_key"],
            *([group[0]] if group else []),
        )
        db.execute(
            "UPDATE ask_offers SET answered=? WHERE digest=?",
            (int(time.time()), digest),
        )
    return page("<h1>Takk for svaret!</h1>Du kan lukke denne siden.")


routes = [
    Route("/ask/offer", create, methods=["POST"]),
    Route("/ask/{token}", respond, methods=["GET", "POST"]),
]
