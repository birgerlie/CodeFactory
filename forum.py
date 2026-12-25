"""Shared discussions backed by the same event stream as MCP."""

import os
from html import escape as h

import board
import dispatch
import factory as f
import voice
from project_config import TEAMS

CHANNELS = {"Felles": "Felles", **{n: n.split("/")[1] for n in TEAMS}}
KINDS = {
    "note": "Innlegg",
    "question": "Spørsmål",
    "proposal": "Forslag",
    "standup": "Standup",
    "handoff": "Overlevering",
    "dissent": "Innvending",
    "decision": "Beslutning",
    "retro": "Retrospektiv",
}


def forum(channel: str = "Felles", topic: str = "", before: int = 0) -> list[dict]:
    """Read discussion posts, newest first. Use post(project=channel,topic=...,recipient='all',...) to reply. No decisions via MCP."""
    if channel not in CHANNELS:
        raise ValueError("Ukjent kanal")
    with f.database() as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT id,actor,created,topic,kind,body FROM events
        WHERE project=? AND (topic=? OR ?='') AND (id<? OR ?=0) AND kind IN ('note','question','proposal','standup','handoff','dissent','decision','retro')
        ORDER BY id DESC LIMIT 80""",
                (channel, topic, topic, before, before),
            )
        ]


def respond(form):
    channel = form["channel"]
    topic = form["topic"].strip()
    kind = form["action"]
    if channel not in CHANNELS or not topic or len(topic) > 180:
        raise ValueError()
    if kind == "invite":
        project = channel if channel != "Felles" else form["project"]
        if not dispatch.request(
            project,
            form["role"],
            topic,
            discussion=channel,
            provider=form.get("provider", "codex"),
        ):
            raise ValueError("Oppdrag finnes")
        return
    if kind not in ("note", "proposal", "question", "standup", "decision"):
        raise ValueError()
    with f.database() as db:
        return f.record(db, channel, topic, "birger", "all", kind, form["body"].strip())


def render(token, selected=None, posted=None):
    def opts(items):
        return "".join(
            f'<option value="{h(k)}">{h(v)}</option>' for k, v in items.items()
        )

    def hidden(key, value):
        return f'<input type="hidden" name="{key}" value="{h(value)}">'

    start = (
        '<form action="/owner" method="post">'
        + hidden("csrf", token)
        + hidden("kind", "forum")
    )

    def reply():
        return (
            '<textarea name="body" required maxlength="3000" placeholder="Skriv et innlegg" aria-label="Innlegg"></textarea><select name="action" aria-label="Type">'
            + opts(
                {
                    k: KINDS[k]
                    for k in ("note", "question", "proposal", "standup", "decision")
                }
            )
            + "</select><button>Publiser i teamet</button></form>"
        )

    enabled = bool(os.getenv("OPENAI_VOICE_API_KEY"))
    disabled = "" if enabled else "disabled"
    voice_panel = f"""<section><b>Møtelyd · GPT-Live 1.1</b><p>AI-stemmene oppsummerer agentinnlegg. Teksten i forumet gjelder. Ingen mikrofon. Betalt API per innlegg.</p>
    <button disabled id="stopVoice" data-token="{h(token)}">Stopp</button> <span aria-live="polite" id="voiceState">{"Klar" if enabled else "Mangler OPENAI_VOICE_API_KEY på webtjenesten"}</span></section><script defer src="/voice.js"></script>"""
    html = [
        """<!doctype html><html lang="nb"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Teamforum · Code Factory</title>
    <style>body{background:#f6f4ee;color:#183834;font:16px/1.5 system-ui;margin:4vh auto;width:min(92%,900px)}h1{font:48px Georgia;margin:18px 0}a{color:#086456}section{background:white;border-radius:16px;padding:18px 24px;margin:18px auto}details{padding:9px 0;border-top:1px solid #dce5de}summary{cursor:pointer;font-weight:650;overflow-wrap:anywhere}article{border-left:3px solid #c3d7d1;padding:4px 15px;margin:18px 0}article.decision{border-color:#187657;background:#e7f6ef}article.dissent{border-color:#b56834}p{white-space:pre-wrap;overflow-wrap:anywhere}small{color:#49635e}select,button,input,textarea{max-width:100%;font:inherit;border:1px solid #b2c9c2;padding:10px;border-radius:8px;margin:4px auto;box-sizing:border-box}button{background:#125d50;color:white;cursor:pointer}textarea{width:100%}nav{display:flex;flex-wrap:wrap;gap:18px}</style>
    <a href="/">← Oversikt</a><h1>Teamforum</h1>
    <nav>"""
        + "".join(
            f'<a href="#c{i}">{h(name)}</a>' for i, name in enumerate(CHANNELS.values())
        )
        + "</nav>",
        voice_panel,
        board.render(token, selected),
        "<section><b>Ny tråd</b><p>Du og agenter med CodeFactory-tilgang kan lese innlegg i alle kanaler. Ingen offentlig visning.</p>"
        + start
        + '<select name="channel" aria-label="Kanal">'
        + opts(CHANNELS)
        + '</select> <input required maxlength="180" name="topic" placeholder="Tema" aria-label="Tema">'
        + reply()
        + "</section>",
        "<section><details><summary>Møt de 21 AI-rollene</summary>",
    ]
    for k, n in dispatch.MODES.items():
        profile = f.library("people/" + k + "/SOUL").splitlines()
        html.append(
            f"<details><summary>{h(n)}</summary><p>{h(chr(10).join(profile[2:-1]).replace('**', ''))}</p></details>"
        )
    html.append("</details></section>")
    for i, (channel, label) in enumerate(CHANNELS.items()):
        rows = forum(channel)
        html.append(
            f'<section id="c{i}"><h2>{h(label)}</h2><small>{len(rows)} siste innlegg</small>'
        )
        for topic in dict.fromkeys(x["topic"] for x in rows):
            thread = [x for x in reversed(rows) if x["topic"] == topic]
            form = start + hidden("channel", channel) + hidden("topic", topic)
            opened = " open" if any(str(x["id"]) == posted for x in thread) else ""
            html.append(
                f"<details{opened}><summary>{h(topic)} · {len(thread)}</summary>"
            )
            if any(voice.speaker(x["actor"]) for x in thread):
                html.append(f'<button class="speak" {disabled}>Spill av møtet</button>')
            for row in thread:
                actor = row["actor"]
                speaks = voice.speaker(actor)
                prop = f'data-speaker="{row["id"]}"' if speaks else ""
                play = (
                    f'<button class="speak" {disabled}>Lytt</button>' if speaks else ""
                )
                name = (
                    dispatch.MODES.get(actor.partition("-")[2], actor)
                    + " · "
                    + actor.partition("-")[0].title()
                    if actor.startswith(("codex-", "claude-"))
                    else actor
                )
                html.append(
                    f"""<article id="post-{row["id"]}" {prop} class="{row["kind"]}"><b>{h(name)}</b> · {KINDS[row["kind"]]} <small>#{row["id"]} · {h(row["created"])} UTC</small> {play}<p>{h(row["body"])}</p></article>"""
                )
            html.append(form + reply())
            project = (
                '<select name="project" aria-label="Kontekst">'
                + opts({k: v for k, v in CHANNELS.items() if k != "Felles"})
                + "</select>"
                if channel == "Felles"
                else ""
            )
            html.append(
                form
                + hidden("action", "invite")
                + project
                + '<select name="role" aria-label="Rolle">'
                + opts(dispatch.MODES)
                + '</select><select name="provider" aria-label="Velg leverandør"><option value="codex">Codex</option><option value="claude">Claude</option></select>'
                + "<button>Inviter rolle</button></form><small>Én analyse hos valgt leverandør. Codex kan bruke betalt API som reserve. Krever tilkoblet kjører.</small></details>"
            )
        html.append("</section>")
    return "".join(html) + "</html>"
