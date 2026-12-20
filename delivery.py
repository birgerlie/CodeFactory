"""Activate a reviewed, checked-in CodeFactory pilot on the exact tested Railway build."""

import hashlib
import json
import os
import re
import time
from html import escape as h
from pathlib import Path

import httpx
import jwt
from starlette.responses import JSONResponse

import buildqueue
import factory as f
import outreach
import pilotgate
import requestflow as flow

PROJECT = "birgerlie/CodeFactory"
FEATURE = "decision-inbox"
ISS = "https://token.actions.githubusercontent.com"
AUD = "https://codefactory-production-873ff543.up.railway.app/pilot/deploy"
RELEASE = json.loads(Path(__file__).with_name("pilot_release.json").read_text())


def verify(token, keys, ref="refs/heads/main", audience=AUD):
    header = jwt.get_unverified_header(token)
    k = next(k for k in keys if k["kid"] == header["kid"] and k["kty"] == "RSA")
    claims = jwt.decode(
        token,
        jwt.PyJWK.from_dict(k, algorithm="RS256").key,
        algorithms=["RS256"],
        issuer=ISS,
        audience=audience,
        options={"require": ["exp", "iat", "nbf"]},
    )
    expected = {
        "repository": PROJECT,
        "repository_id": "1504454738",
        "event_name": "push",
        "ref": ref,
        "sub": "repo:birgerlie@369618/CodeFactory@1504454738:ref:" + ref,
        "workflow_ref": PROJECT + "/.github/workflows/ci.yml@" + ref,
    }
    if (
        any(claims.get(k) != v for k, v in expected.items())
        or not re.fullmatch("[a-f0-9]{40}", claims["sha"])
        or not claims["run_id"].isdigit()
    ):
        raise ValueError()
    return claims


def identity():
    return outreach.user_key(PROJECT, os.environ["GITHUB_OWNER_ID"]), outreach._digest(
        PROJECT, "segment", "owner"
    )


def footprint():
    digest = hashlib.sha256()
    for name in (
        "delivery.py",
        "pilot_release.json",
        "web.py",
        "requestflow.py",
        "pilotgate.py",
        "overview.py",
        "outreach.py",
        "factory.py",
    ):
        digest.update(
            hashlib.sha256(Path(__file__).with_name(name).read_bytes()).digest()
        )
    return digest.hexdigest()


def activate(db, sha, run):
    if not sha or sha != os.getenv("RAILWAY_GIT_COMMIT_SHA"):
        raise ValueError()
    db.execute("BEGIN IMMEDIATE")
    flow.init(db)
    r = flow.get(db, RELEASE["request_id"])
    if (r["project"], r["feature"], r["task"], r["user_key"], r["segment"]) != (
        PROJECT,
        RELEASE["feature"],
        RELEASE["task"],
        *identity(),
    ) or r["feature"] != FEATURE:
        raise ValueError()
    previous = pilotgate.results(db, r["id"])
    db.execute(
        "CREATE TABLE IF NOT EXISTS attestations (sha TEXT PRIMARY KEY, attempt INTEGER, footprint TEXT, run TEXT)"
    )
    if previous["attempt"]:
        if previous["status"] != "active" or r["stage"] not in (
            "pilot",
            "peers",
            "board",
            "all",
        ):
            return None
        attempt = previous["attempt"]
        if not db.execute(
            "SELECT 1 FROM attestations WHERE attempt=? AND footprint=?",
            (attempt, footprint()),
        ).fetchone():
            import autodev

            if not autodev.compatible(db, attempt, footprint()):
                return None
        db.execute(
            "INSERT OR IGNORE INTO attestations VALUES(?,?,?,?)",
            (sha, attempt, footprint(), run),
        )
        return attempt
    if (
        r["stage"] != "build"
        or db.execute(
            "SELECT 1 FROM pilot_trials WHERE project=? AND feature=? AND paused=0 AND expires_at>?",
            (PROJECT, FEATURE, int(time.time())),
        ).fetchone()
    ):
        raise ValueError()
    attempt = pilotgate.arm(db, r["id"], PROJECT, FEATURE, r["user_key"], sha)
    db.execute(
        "INSERT INTO participants(attempt,user_key) VALUES(?,?)",
        (attempt, r["user_key"]),
    )
    db.execute(
        "INSERT INTO attestations VALUES(?,?,?,?)", (sha, attempt, footprint(), run)
    )
    buildqueue.done(db, r["id"])
    flow.move(
        db,
        r,
        "pilot",
        f"Kun innsender har tilgang til {sha[:12]}. Åpne en sak på forsiden og vurder om den var enklere å finne. https://github.com/{PROJECT}/actions/runs/{run}",
    )
    return attempt


async def deploy(req):
    auth = req.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or len(auth) > 12000:
        return JSONResponse({}, 403)
    try:
        token = auth[7:]
        if jwt.get_unverified_header(token).get("alg") != "RS256":
            raise ValueError()
        async with httpx.AsyncClient(timeout=5) as client:
            keys = (
                (await client.get(ISS + "/.well-known/jwks"))
                .raise_for_status()
                .json()["keys"]
            )
        c = verify(token, keys)
    except httpx.HTTPError:
        return JSONResponse({}, 503)
    except (
        jwt.PyJWTError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        StopIteration,
    ):
        return JSONResponse({}, 403)
    if c["sha"] != os.getenv("RAILWAY_GIT_COMMIT_SHA"):
        return JSONResponse({}, 409)
    try:
        with f.database() as db:
            return JSONResponse({"attempt": activate(db, c["sha"], c["run_id"])})
    except ValueError:
        return JSONResponse({}, 422)


def active(db):
    flow.init(db)
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='attestations'"
    ).fetchone():
        return None
    key, segment = identity()
    t = db.execute(
        """SELECT t.*,p.used,p.outcome AS answer FROM pilot_trials t JOIN participants p ON p.attempt=t.attempt AND p.user_key=t.user_key WHERE t.project=? AND t.feature=? AND t.user_key=? AND t.attempt IN (SELECT attempt FROM attestations WHERE sha=?) AND t.paused=0""",
        (PROJECT, FEATURE, key, os.getenv("RAILWAY_GIT_COMMIT_SHA")),
    ).fetchone()
    if t and flow.gate(db, t, key, segment, "check", {}):
        return t


def items(db):
    result = {}
    for row in db.execute(
        """SELECT * FROM requests r WHERE stage='ask' OR (stage='board' AND EXISTS(SELECT 1 FROM pilot_trials t WHERE t.request_id=r.id AND paused=0 AND expires_at>?)) ORDER BY id DESC""",
        (int(time.time()),),
    ):
        result["r" + str(row["id"])] = (
            row["project"],
            ("Åpne for alle? " if row["stage"] == "board" else "Sende til utvikling? ")
            + row["feature"],
            row["body"],
        )
    for row in db.execute(
        """SELECT e.* FROM events e JOIN edges x ON x.event=e.id AND x.relation='challenges' WHERE e.kind='dissent' AND NOT EXISTS (SELECT 1 FROM edges y JOIN events d ON d.id=y.event WHERE y.relation='rulesOn' AND y.object=x.subject AND d.project=e.project) ORDER BY e.id DESC"""
    ):
        result["d" + str(row["id"])] = (row["project"], row["topic"], row["body"])
    return result


def hidden(csrf, t):
    return f'<input type="hidden" name="csrf" value="{h(csrf)}"><input type="hidden" name="attempt" value="{t["attempt"]}">'


def survey(csrf, t, opened=False):
    if t["answer"]:
        return '<p>Takk for vurderingen. <a href="/requests">Følg piloten</a></p>'
    if not (opened or t["used"]):
        return ""
    return f"""<form action="/owner" method="post">{hidden(csrf, t)}<input type="hidden" name="kind" value="rating"><p><b>Var det enklere å finne saken fra forsiden?</b></p>
 <button name="outcome" value="better">Bedre</button> <button name="outcome" value="same">Uendret</button> <button name="outcome" value="worse">Verre</button></form>"""


STYLE = """<style>.dec{border:1px solid #c0dacf;border-top:4px solid #126755}.dec h2{margin:4px 0 12px}.dec a{color:#075949}.dec .row{display:block;text-decoration:none;border-top:1px solid #d9e3de;padding:14px 0;font-weight:650}.dec .row:hover{text-decoration:underline}.dec small{display:block;font-size:13px;font-weight:500}.dec button{background:#115d50;color:white;font:inherit;border:0;border-radius:8px;padding:10px 15px;cursor:pointer}.dec form{margin-top:16px}</style>"""


def panel(csrf):
    with f.database() as db:
        t = active(db)
        if not t:
            return ""
        rows = items(db)
        links = "".join(
            f'<a class="row" href="/decision?item={k}&amp;attempt={t["attempt"]}"><small>{h(p.split("/")[-1])} · {"Produktstyret" if k.startswith("r") else "Åpen innvending"}</small>{h(title)} ↗</a>'
            for k, (p, title, _) in rows.items()
        )
        return (
            STYLE
            + f'<section class="dec"><small>PILOT · KUN DEG</small><h2>Til beslutning · {len(rows)}</h2>'
            + (links or "<p>Ingen åpne eiersaker.</p>")
            + "<small>Produktstyret og innvendinger i CodeFactory. GitHub vises lenger ned.</small>"
            + survey(csrf, t)
            + "</section>"
        )


def detail(csrf, item, attempt, clicked=False):
    with f.database() as db:
        t = active(db)
        if not t or str(t["attempt"]) != attempt or item not in (rows := items(db)):
            raise ValueError()
        p, title, body = rows[item]
        if item.startswith("r"):
            controls = flow.page(csrf, only=int(item[1:]), embedded=True)
        else:
            controls = f"""<p>{h(body)}</p><form action="/owner" method="post">{hidden(csrf, t)}<input type="hidden" name="kind" value="resolve"><input type="hidden" name="item" value="{item}"><label>Din beslutning<textarea name="body" required maxlength="1000"></textarea></label><button>Lagre beslutning</button></form>"""
        if clicked and not t["used"]:
            flow.gate(db, t, *identity(), "used", {"attempt": t["attempt"]})
        return (
            flow.learning.STYLE
            + STYLE
            + f'<nav><a href="/">← Forsiden</a></nav><section class="dec"><small>{h(p)}</small><h2>{h(title)}</h2>{controls}</section><section class="dec">{survey(csrf, t, True)}</section>'
        )


def action(form, opened):
    with f.database() as db:
        db.execute("BEGIN IMMEDIATE")
        t = active(db)
        if not t or str(t["attempt"]) != form["attempt"] or opened != form["attempt"]:
            raise ValueError()
        payload = {"attempt": t["attempt"]}
        if not flow.gate(db, t, *identity(), "used", payload):
            raise ValueError()
        if form["kind"] == "rating":
            value = form["outcome"]
            if value not in ("better", "same", "worse") or not flow.gate(
                db, t, *identity(), "feedback", payload | {"outcome": value}
            ):
                raise ValueError()
            f.record(
                db,
                PROJECT,
                "BML 02 · Beslutninger",
                "pilot",
                "all",
                "retro",
                "Innsender åpnet en sak fra beslutningslisten og svarte "
                + {"better": "bedre", "same": "uendret", "worse": "verre"}[value]
                + ". Ett svar. Ingen konklusjon for andre brukere.",
            )
        else:
            item = form["item"]
            if not item.startswith("d") or item not in (rows := items(db)):
                raise ValueError()
            p, title, _ = rows[item]
            i = f.record(db, p, title, "birger", "all", "decision", form["body"])
            f.edge(db, i, "decision:" + str(i), "rulesOn", "dissent:" + item[1:])
