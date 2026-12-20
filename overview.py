"""Render a portable, read-only snapshot. No network access."""

from datetime import datetime
from html import escape

from factory import catalog, database, graph


def h(s):
    return escape(str(s))


def page():
    with database() as db:
        projects = [
            r[0]
            for r in db.execute(
                "SELECT project FROM events GROUP BY project ORDER BY max(id) DESC"
            )
        ]
        events = [dict(r) for r in db.execute("SELECT * FROM events ORDER BY id DESC")]
    out = [
        """<!doctype html><html lang="nb"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Code Factory · Oversikt</title><style>
body{background:#f6f4ee;color:#172f32;margin:5vh auto;width:min(90%,1020px);font:16px/1.5 system-ui}h1{font:600 clamp(35px,6vw,68px) Georgia;letter-spacing:-.04em;margin:20px 0}small{color:#456061}section,article{background:white;padding:18px 24px;border-radius:12px;margin:12px 0;overflow-wrap:anywhere}
header{color:#086757;font-weight:800;letter-spacing:2px}h2{font-size:21px;margin:32px 0 8px}p{margin:5px 0 14px}summary{cursor:pointer;padding:8px 0;font-weight:600}article{border-left:5px solid #c06831}details{border-top:1px solid #d9e3de}b{color:#006956}
</style><header>CODE FACTORY　 /　 OVERSIKT</header><h1>Hva trenger deg?</h1>"""
    ]
    out.append(
        "<small>Øyeblikksbilde · "
        + datetime.now().astimezone().strftime("%d.%m.%Y %H:%M %Z")
        + " · "
        + str(len(projects))
        + " aktive prosjektmapper</small>"
    )
    import board
    import portfolio

    out.append(board.pending())

    out.append(portfolio.render())
    issues = 0
    for p in projects:
        for n in graph(p, mode="dissent"):
            out.append(
                f"<article><strong>{h(p)} · {h(n['subject'])} · {h(n['actor'])}</strong><p>{h(n['body'])}</p></article>"
            )
            issues += 1
    if not issues:
        out.append("<section>Ingen åpne innvendinger er registrert.</section>")
    for p in projects:
        items = [e for e in events if e["project"] == p]
        out.append(f"<h2>{h(p)}</h2><section>")
        for g in graph(p):
            if g["relation"] == "improves":
                out.append(
                    f"<b>{h(g['subject'])} · {h(g['topic'])}</b><p>{h(g['object'][8:])} — {h(g['body'])}</p>"
                )
        for n in graph(p, mode="gaps"):
            out.append(
                "<p>Venter på måling · " + h(n["object"].split(" ", 1)[-1]) + "</p>"
            )
        for e in [
            i for i in items if i["recipient"] == "birger" and i["kind"] != "dissent"
        ][:1]:
            out.append(
                "<p><b>Til deg · " + h(e["actor"]) + "</b> " + h(e["body"]) + "</p>"
            )
        out.append("<details><summary>Aktivitet og overleveringer</summary>")
        for e in items:
            out.append(
                f"<small>#{e['id']} · {h(e['created'])} UTC · {h(e['actor'])} → {h(e['recipient'])} · {h(e['kind'])}</small><p>{h(e['topic'])} · {h(e['body'])}</p>"
            )
        out.append("</details><details><summary>Graf og avhengigheter</summary>")
        for e in graph(p):
            out.append(
                f"<p>{h(e['subject'])} <b>→ {h(e['relation'])} →</b> {h(e['object'])} <small>#{e['event']}</small></p>"
            )
        out.append("</details></section>")
    out.append("<h2>Tjenestekatalog</h2><section>")
    for s in catalog():
        out.append(
            f"<details><summary>{h(s['provider'])} · {h(s['status'])}</summary>{h(s['value'])}<p>{h(s['skip'])}</p></details>"
        )
    return "".join(out) + "</section></html>"


if __name__ == "__main__":
    print(page())
