"""GitHub account login and protected Streamable HTTP for agent sessions."""

import hashlib
import hmac
import json
import os
import re
import secrets
from contextlib import asynccontextmanager
from html import escape
from urllib.parse import urlsplit

import httpx
from authlib.integrations.starlette_client import OAuth
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from starlette.routing import Mount, Route

import autodev
import board
import delivery
import discovery
import dispatch
import factory as f
import forum
import learning
import outreach
import overview
import pilotgate
import portfolio
import requestflow
import stories
import teams
import voice

URL = os.environ["FACTORY_URL"].rstrip("/")
OWNER = os.environ["GITHUB_OWNER_ID"]
KEY = os.environ["FACTORY_AGENT_KEY"]
assert len(KEY) >= 32 and len(os.environ["SESSION_KEY"]) >= 32 and OWNER.isdigit()
f.HOME.mkdir(parents=True, exist_ok=True)
CREDS = f.HOME / "github-app.json"


def creds():
    return json.loads(CREDS.read_text()) if CREDS.exists() else {}


def oauth():
    c = creds()
    return OAuth().register(
        "github",
        client_id=c["client_id"],
        client_secret=c["client_secret"],
        authorize_url="https://github.com/login/oauth/authorize",
        access_token_url="https://github.com/login/oauth/access_token",
        api_base_url="https://api.github.com/",
        client_kwargs={
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "client_secret_post",
        },
    )


def panel(title, body):
    return HTMLResponse(
        """<!doctype html><html lang="nb"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Code Factory</title><style>body{background:#f6f4ee;color:#163834;max-width:520px;margin:18vh auto;padding:24px;font:17px/1.6 system-ui}h1{font:54px Georgia;margin:20px 0}button,a{display:inline-block;text-decoration:none;background:#10594d;color:white;border:0;border-radius:12px;padding:14px 22px;font:inherit;cursor:pointer}small{font-weight:bold;letter-spacing:2px}</style><small>CODE FACTORY</small><h1>"""
        + title
        + "</h1>"
        + body
        + "</html>"
    )


def denied():
    return PlainTextResponse("Ingen tilgang", 403)


def owner(r):
    return r.session.get("owner") == OWNER


async def health(r):
    return PlainTextResponse("ok")


async def home(r):
    if not owner(r):
        if not creds():
            state = secrets.token_urlsafe(32)
            r.session["setup"] = state
            manifest = {
                "name": "CodeFactory-" + urlsplit(URL).hostname.split(".")[0][-8:],
                "url": URL,
                "public": False,
                "redirect_url": URL + "/register",
                "callback_urls": [URL + "/callback"],
                "hook_attributes": {"url": URL + "/hook", "active": True},
                "default_permissions": {"issues": "read", "pull_requests": "read"},
                "default_events": [
                    "issues",
                    "issue_comment",
                    "pull_request",
                    "pull_request_review_comment",
                ],
            }
            return panel(
                "Koble til GitHub",
                '<p>Registrer en privat GitHub-app på eierkontoen. Innlogging gir ingen andre tilgang. Velg eventuelt repoer for lesende tilbakemeldinger ved installasjon.</p><form method="post" action="https://github.com/settings/apps/new?state='
                + state
                + '"><input type="hidden" name="manifest" value="'
                + escape(json.dumps(manifest))
                + '"><button>Opprett GitHub-app</button></form>',
            )
        return panel(
            "Din oversikt",
            '<p>Mål, beslutninger og aktivitet på tvers av prosjekter.</p><a href="/login">Logg inn med GitHub</a>',
        )
    content = await run_in_threadpool(overview.page)
    if r.session.get("sync_error"):
        content = content.replace(
            "</h1>",
            "</h1><article>GitHub kunne ikke oppdateres. Sjekk tidspunktet på siste oversikt.</article>",
        )
    token = r.session.setdefault("csrf", secrets.token_urlsafe())
    if os.environ.get("RUNNER_KEY"):
        content = content.replace("</h1>", "</h1>" + dispatch.panel(token))
    content = content.replace(
        "</h1>",
        f'</h1><a href="/requests">Produktstyret{requestflow.attention()}</a> · <a href="/learn">Brukerinnsikt og forsøk</a>　·　<a href="/forum">Teamforum</a>　·　<a href="/dot">Kort status for Dot</a>'
        + discovery.panel(token),
    )
    content = content.replace(
        "</h1>", "</h1>" + delivery.panel(token) + autodev.panel(token), 1
    )
    controls = (
        '''<section><details><summary>Melding eller eierbeslutning</summary>
    <form method="post" action="/owner"><input type="hidden" name="csrf" value="'''
        + token
        + '''">
    <p><input required name="project" placeholder="Prosjekt" aria-label="Prosjekt">
    <select name="kind"><option value="note">Melding</option><option value="decision">Beslutning</option></select></p>
    <p><input name="node" required placeholder="Tråd eller node-ID" aria-label="Tråd eller node-ID">
    <input name="recipient" value="all" aria-label="Mottaker"></p>
    <textarea name="body" required maxlength="8000" aria-label="Innhold"></textarea>
    <button>Lagre</button></form></details>
    <form method="post" action="/logout"><input type="hidden" name="csrf" value="'''
        + token
        + """"><button>Logg ut</button></form></section>"""
    )
    return HTMLResponse(content.replace("</html>", controls + "</html>"))


async def register(r):
    state = r.session.pop("setup", None)
    code = r.query_params.get("code", "")
    if (
        creds()
        or not state
        or r.query_params.get("state") != state
        or not re.fullmatch("[A-Za-z0-9_-]{5,256}", code)
    ):
        return denied()
    async with httpx.AsyncClient(timeout=15) as http:
        res = await http.post(
            "https://api.github.com/app-manifests/" + code + "/conversions",
            headers={"Accept": "application/vnd.github+json"},
        )
    if res.status_code != 201:
        return denied()
    app = res.json()
    if str(app["owner"]["id"]) != OWNER:
        return denied()
    with CREDS.open("x") as file:
        json.dump(
            {
                k: app[k]
                for k in ("client_id", "client_secret", "webhook_secret", "slug")
            },
            file,
        )
    return RedirectResponse("/login", 303)


async def login(r):
    if not creds():
        return RedirectResponse("/")
    return await oauth().authorize_redirect(r, URL + "/callback")


async def callback(r):
    if not creds():
        return denied()
    try:
        provider = oauth()
        token = await provider.authorize_access_token(r)
        result = await provider.get("user", token=token)
        result.raise_for_status()
        account = result.json()
    except Exception:  # noqa: BLE001 - never expose provider errors to the browser
        r.session.clear()
        return denied()
    r.session.clear()
    if str(account.get("id")) != OWNER:
        return denied()
    r.session["owner"] = OWNER
    if token.get("access_token"):
        try:
            await portfolio.refresh(token["access_token"], OWNER)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            print(
                "GitHub sync failed",
                type(exc).__name__,
                str(exc)[:70] if type(exc) is ValueError else "",
                flush=True,
            )
            r.session["sync_error"] = True
    return RedirectResponse("/", 303)


async def write(r):
    if r.headers.get("origin") != URL:
        return denied()
    form = await r.form()
    if (
        not owner(r)
        or not r.session.get("csrf")
        or form.get("csrf") != r.session["csrf"]
    ):
        if form.get("kind") == "forum" and form.get("action") in forum.KINDS:
            retry = (
                '<a href="/forum" target="_blank" rel="noopener">Åpne forumet på nytt</a>'
                if owner(r)
                else '<a href="/login" target="_blank" rel="noopener">Logg inn igjen</a>'
            )
            return HTMLResponse(
                learning.STYLE
                + f'<section><h2>Innlegget er ikke publisert</h2><p>Økten er endret. Kopier utkastet før du prøver på nytt.</p><p>{escape(form.get("channel", ""))} · {escape(form.get("topic", ""))}</p><textarea readonly rows="8">{escape(form.get("body", ""))}</textarea>{retry}</section>',
                403,
            )
        return denied()
    if r.url.path == "/logout":
        r.session.clear()
        return RedirectResponse("/", 303)
    try:
        if form["kind"] == "develop":
            try:
                return RedirectResponse(autodev.action(form), 303)
            except ValueError:
                return panel(
                    "Kunne ikke oppdatere piloten",
                    '<a href="/#autodev">Oppdater og prøv igjen</a>',
                )
        if form["kind"] in ("rating", "resolve"):
            delivery.action(form, r.session.get("opened"))
            return RedirectResponse(
                f"/requests#request-{delivery.RELEASE['request_id']}"
                if form["kind"] == "rating"
                else "/",
                303,
            )
        if form["kind"] == "request":
            try:
                requestflow.change(form)
            except ValueError as e:
                if not str(e):
                    raise
                # Keep what the owner wrote, even when the step itself is refused.
                saved = ""
                try:
                    requestflow.change({**form, "action": "save"})
                    saved = "Vurderingen din er lagret. "
                except ValueError:
                    pass
                return panel(
                    "Ikke sendt ennå",
                    f'<p>{saved}{escape(str(e))}.</p><a href="/requests#request-{int(form["id"])}">Tilbake til saken</a>',
                )
            return RedirectResponse("/requests", 303)
        if form["kind"] == "cycle":
            try:
                return RedirectResponse(learning.change(form), 303)
            except ValueError:
                return HTMLResponse(
                    learning.STYLE
                    + '<section>Kontroller utvalg, fase og at oppgaven ikke har et aktivt forsøk. <a href="/learn">Tilbake</a></section>',
                    400,
                )
        if form["kind"] == "followup":
            try:
                board.update(form)
            except (KeyError, ValueError):
                return panel(
                    "Oppdater tavlen",
                    '<p>Kontroller at oppgaven fortsatt er den samme. Ingen endring lagret.</p><a href="/forum">Til tavlen</a>',
                )
            if form["action"] == "complete":
                try:
                    path = outreach.offer(
                        "birgerlie/CodeFactory",
                        "standup-board",
                        OWNER,
                        f"standup:{form['event']}:{form['role']}:{form['revision']}",
                        "owner",
                    )["path"]
                    if path:
                        r.session["offer"] = path
                except (ValueError, outreach.Throttled):
                    pass
            return RedirectResponse("/forum", 303)
        if form["kind"] == "forum":
            event = forum.respond(form)
            return RedirectResponse(
                f"/forum?post={event}#post-{event}" if event else "/forum", 303
            )
        if form["kind"] == "research":
            discovery.capture(form["project"], form["source"], form["body"])
            return RedirectResponse("/", 303)
        if form["kind"] == "codex" and os.environ.get("RUNNER_KEY"):
            dispatch.request(
                form["project"],
                form["mode"],
                form.get("focus", ""),
                form.get("preference", "auto"),
            )
            return RedirectResponse("/", 303)
        if form["kind"] == "toggle":
            with f.database() as db:
                dispatch.init(db)
                db.execute(
                    "INSERT OR REPLACE INTO switches VALUES('auto',?)",
                    (int(form["enabled"] == "1"),),
                )
            return RedirectResponse("/", 303)
        project, node, body = [form[k] for k in ("project", "node", "body")]
        with f.database() as db:
            if form["kind"] == "decision":
                if not re.fullmatch("(task|goal|dissent):[0-9]+", node):
                    raise ValueError()
                f.existing(db, project, node)
                i = f.record(db, project, node, "birger", "all", "decision", body)
                db.execute(
                    "INSERT INTO edges VALUES(?,?,?,?)",
                    (i, f"decision:{i}", "rulesOn", node),
                )
            else:
                f.record(db, project, node, "birger", form["recipient"], "note", body)
    except (KeyError, ValueError):
        return PlainTextResponse("Kontroller prosjekt og node-ID", 400)
    return RedirectResponse("/", 303)


async def hook(r):
    secret = creds().get("webhook_secret")
    if not secret:
        return denied()
    body = bytearray()
    async for part in r.stream():
        body.extend(part)
        if len(body) > 4_000_000:
            return PlainTextResponse("Too large", 413)
    if not hmac.compare_digest(
        "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(),
        r.headers.get("x-hub-signature-256", ""),
    ):
        return denied()
    data = json.loads(body)
    repo = data.get("repository", {})
    if (
        repo.get("full_name") not in teams.TEAMS
        or str(repo.get("owner", {}).get("id")) != OWNER
    ):
        return PlainTextResponse("ok")
    teams.receive(data)
    if repo.get("private") and data.get("action") == "opened":
        pr = data.get("pull_request")
        entry = pr or data.get("issue")
        if entry and not entry.get("draft"):
            dispatch.automatic(
                repo["full_name"],
                "review" if pr else "feedback",
                "open:" + str(entry["number"]),
                "Vurder #" + str(entry["number"]),
            )
    if str(
        data.get("repository", {}).get("owner", {}).get("id")
    ) == OWNER and not data.get("comment"):
        portfolio.update(data)
    item = data.get("comment") or data.get("pull_request") or data.get("issue")
    if (
        item
        and data["action"] in ["opened", "created", "edited", "reopened"]
        and str(data["repository"]["owner"]["id"]) == OWNER
    ):
        repo = data["repository"]["full_name"]
        text = (item.get("title", "") + "\n" + (item.get("body") or "")).strip()
        if text:
            f.feedback(repo, "github", item["node_id"], text[:8000], item["html_url"])
    return PlainTextResponse("ok")


mcp = f.mcp_app(
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[urlsplit(URL).netloc],
        allowed_origins=[URL],
    ),
)


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        yield


async def decision_page(r):
    if not owner(r):
        return denied()
    try:
        attempt = r.query_params["attempt"]
        content = delivery.detail(
            r.session["csrf"],
            r.query_params["item"],
            attempt,
            r.headers.get("sec-fetch-user") == "?1"
            and r.headers.get("sec-fetch-site") == "same-origin",
        )
        r.session["opened"] = attempt
        return HTMLResponse(content, headers={"Cache-Control": "no-store"})
    except (KeyError, ValueError):
        return RedirectResponse("/", 303)


async def requests_page(r):
    if not owner(r):
        return denied()
    return HTMLResponse(
        requestflow.page(r.session.setdefault("csrf", secrets.token_urlsafe()))
    )


async def learn_page(r):
    if not owner(r):
        return denied()
    return HTMLResponse(
        learning.page(r.session.setdefault("csrf", secrets.token_urlsafe()), URL)
    )


async def forum_page(r):
    if not owner(r):
        return denied()
    path = r.session.pop("offer", None)
    html = forum.render(
        r.session.setdefault("csrf", secrets.token_urlsafe()),
        r.query_params.get("event"),
        r.query_params.get("post"),
    )
    if path:
        html = html.replace(
            "</h1>",
            f'</h1><section>Oppgaven er fullført. <a href="{escape(path)}">Hva kunne vi gjort bedre på tavlen?</a> · Frivillig</section>',
            1,
        )
    return HTMLResponse(html)


async def dot(r):
    from starlette.responses import JSONResponse

    if not owner(r):
        return denied()
    return JSONResponse(discovery.brief())


async def voice_js(r):
    from pathlib import Path

    if not owner(r):
        return denied()
    return PlainTextResponse(
        Path(__file__).with_name("voice.js").read_text(),
        media_type="application/javascript",
    )


routes = [
    *outreach.routes,
    *pilotgate.routes,
    *stories.routes,
    Route("/develop", autodev.endpoint, methods=["POST"]),
    Route("/develop/ci", autodev.endpoint, methods=["POST"]),
    Route("/decision", decision_page),
    Route("/pilot/deploy", delivery.deploy, methods=["POST"]),
    Route("/requests", requests_page),
    Route("/pilot/ready", requestflow.ready, methods=["POST"]),
    Route("/voice", voice.play, methods=["POST"]),
    Route("/voice.js", voice_js),
    Route("/learn", learn_page),
    Route("/receipt/{key}", learning.receipt),
    Route("/f/{token}", learning.survey, methods=["GET", "POST"]),
    Route("/forum", forum_page),
    Route("/dot", dot),
    Route("/pulse", discovery.pulse, methods=["POST", "OPTIONS"]),
    Route("/", home),
    Route("/health", health),
    Route("/login", login),
    Route("/register", register),
    Route("/callback", callback),
    Route("/owner", write, methods=["POST"]),
    Route("/logout", write, methods=["POST"]),
    Route("/hook", hook, methods=["POST"]),
    Route("/runner", dispatch.runner, methods=["POST"]),
    Mount("/", app=mcp.streamable_http_app()),
]
site = Starlette(routes=routes, lifespan=lifespan)
site.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_KEY"],
    https_only=True,
    same_site="lax",
    max_age=28800,
    session_cookie="__Host-factory",
)


async def app(scope, receive, send):
    if scope["type"] == "http":
        if (
            not scope["path"].startswith(("/f/", "/receipt/", "/ask/", "/story/"))
            and scope["path"]
            not in {
                "/",
                "/health",
                "/login",
                "/register",
                "/callback",
                "/owner",
                "/logout",
                "/hook",
                "/runner",
                "/learn",
                "/requests",
                "/decision",
                "/develop",
                "/develop/ci",
                "/pilot/deploy",
                "/pilot/check",
                "/pilot/used",
                "/pilot/ready",
                "/pilot/feedback",
                "/forum",
                "/dot",
                "/pulse",
                "/voice",
                "/voice.js",
            }
            and (
                scope["path"] != "/mcp"
                or not hmac.compare_digest(
                    Headers(scope=scope).get("authorization", "").encode(),
                    ("Bearer " + KEY).encode(),
                )
            )
        ):
            return await denied()(scope, receive, send)

        async def safe(message):
            if message["type"] == "http.response.start":
                message["headers"].extend(
                    [
                        (b"cache-control", b"no-store"),
                        (
                            b"referrer-policy",
                            b"same-origin"
                            if scope["path"]
                            in (
                                "/",
                                "/forum",
                                "/decision",
                                "/develop",
                                "/develop/ci",
                                "/owner",
                                "/learn",
                                "/requests",
                            )
                            else b"strict-origin"
                            if scope["path"].startswith(("/ask/", "/f/", "/story/"))
                            else b"no-referrer",
                        ),
                        (
                            b"content-security-policy",
                            b"default-src 'none'; script-src 'self'; connect-src 'self'; media-src 'self' blob:; style-src 'unsafe-inline'; form-action 'self' https://github.com; frame-ancestors 'none'; base-uri 'none'",
                        ),
                    ]
                )
            await send(message)

        return await site(scope, receive, safe)
    return await site(scope, receive, send)
