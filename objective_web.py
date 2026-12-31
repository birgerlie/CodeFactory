"""Owner-facing forms in the existing authenticated web app."""
import json
import secrets
from html import escape

from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse

import objectives
from project_config import TEAMS


def render(identity, project, csrf):
    def form(action, fields, label):
        return (f'<form method="post" action="/objectives"><input type="hidden" name="csrf" value="{escape(csrf)}">'
                f'<input type="hidden" name="project" value="{escape(project)}">'
                f'<input type="hidden" name="action" value="{action}">{fields}<button>{label}</button></form>')

    def field(name, value, label):
        return (f'<label>{label}<input required name="{name}" value="{escape(str(value))}"></label>')

    def hidden(name, value):
        return f'<input type="hidden" name="{name}" value="{escape(str(value))}">'

    options = "".join(f'<option {"selected" if p == project else ""}>{escape(p)}</option>' for p in TEAMS)
    content = ['<!doctype html><html lang="nb"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Mål · Code Factory</title>',
               '<style>body{font:16px system-ui;background:#f6f4ee;color:#163834;max-width:960px;margin:auto;padding:24px}form,section{padding:12px;margin:12px 0;border:1px solid #c4d4cd;border-radius:8px}label{display:block;margin:8px 0}input,textarea,select,button{font:inherit;padding:6px;max-width:95%}textarea{width:95%}pre{white-space:pre-wrap;overflow-wrap:anywhere}button{cursor:pointer}</style>',
               '<a href="/">Code Factory</a><h1>Mål og delmål</h1>',
               f'<form method="get"><label>Prosjekt <select name="project">{options}</select></label><button>Vis</button></form>']
    items = objectives.list_objectives(identity, project)
    parent_options = '<option value="">Hovedmål</option>' + "".join(
        f'<option value="{escape(x["id"])}">{escape(x["title"])}</option>' for x in items)
    content.append('<h2>Opprett mål</h2>' + form("create",
        hidden("key", secrets.token_urlsafe()) + field("title", "", "Tittel") +
        field("outcome", "", "Ønsket utfall") + field("metric", "", "Måling") +
        field("why", "", "Hvorfor") +
        '<label>Begrensninger (én per linje)<textarea name="constraints"></textarea></label>' +
        f'<label>Forelder<select name="parent_id">{parent_options}</select></label>', "Opprett"))
    for obj in items:
        item = objectives.get_objective(identity, project, obj["id"], True)
        node, revision = item["id"], item["revision"]
        content.append(f'<section><h2>{escape(item["title"])}</h2><p>{escape(node)} · revisjon {revision} · {escape(item["status"])}</p>'
                       f'<p>{escape(item["outcome"])} · {escape(item["metric"])}</p>'
                       f'<p>Forelder: {escape(item["parent_id"] or "Ingen")}</p>'
                       f'<details><summary>Historikk og konsekvensanalyse</summary><pre>{escape(json.dumps(item, ensure_ascii=False, indent=2))}</pre></details>')
        content.append(form("propose", hidden("node", node) + hidden("revision", revision) +
            '<label>Endring (JSON, f.eks. {"title":"Ny tittel"})<textarea required name="patch"></textarea></label>' +
            field("rationale", "", "Begrunnelse"), "Lag endringsforslag"))
        for proposal in item["proposals"]:
            if proposal["decision"] is None:
                content.append(f'<h3>Forslag {proposal["id"]}</h3><pre>{escape(json.dumps(proposal, ensure_ascii=False, indent=2))}</pre>')
                content.append(form("decide", hidden("proposal", proposal["id"]) +
                    hidden("revision", proposal["expected_revision"]) +
                    '<label>Valg<select name="decision"><option value="approve">Godkjenn</option><option value="reject">Avvis</option></select></label>' +
                    field("rationale", "", "Begrunnelse"), "Lagre beslutning"))
        content.append('</section>')
    return "".join(content) + "</html>"


async def endpoint(request, owner_account, origin):
    if request.session.get("owner") != owner_account:
        return PlainTextResponse("Ingen tilgang", 403)
    identity = objectives.owner_identity(owner_account)
    try:
        if request.method == "GET":
            project = request.query_params.get("project", "birgerlie/CodeFactory")
            csrf = request.session.setdefault("csrf", secrets.token_urlsafe())
            return HTMLResponse(await run_in_threadpool(render, identity, project, csrf))
        if request.headers.get("origin") != origin:
            return PlainTextResponse("Ingen tilgang", 403)
        form = await request.form()
        if not request.session.get("csrf") or form.get("csrf") != request.session["csrf"]:
            return PlainTextResponse("Ingen tilgang", 403)
        project = form["project"]
        action = form["action"]
        if action == "create":
            await run_in_threadpool(objectives.create_objective, identity, project,
                form["title"], form["outcome"], form["metric"],
                [s.strip() for s in form["constraints"].splitlines() if s.strip()],
                form["key"], form.get("parent_id") or None, form["why"])
        elif action == "propose":
            await run_in_threadpool(objectives.propose_objective_change, identity, project,
                form["node"], int(form["revision"]), json.loads(form["patch"]), form["rationale"], [])
        elif action == "decide":
            await run_in_threadpool(objectives.decide_objective_change, identity, project,
                int(form["proposal"]), int(form["revision"]), form["decision"], form["rationale"])
        else:
            raise ValueError("Unknown action")
        from urllib.parse import urlencode
        return RedirectResponse("/objectives?" + urlencode({"project": project}), 303)
    except PermissionError:
        return PlainTextResponse("Ingen tilgang", 403)
    except (ValueError, KeyError, TypeError):
        return HTMLResponse('<p>Ugyldig eller utdatert forespørsel. Ingen endring lagret.</p><a href="/objectives">Tilbake til mål</a>', 400)
