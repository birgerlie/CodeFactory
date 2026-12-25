"""Owner-only controls and scorecards for the fixed model library."""

from html import escape as h

from runner import suite_v1 as suite
from runner.model_runtime import MODELS

from . import library


def amount(value):
    return "–" if value is None else f"{value:,}".replace(",", " ")


def card(rows):
    summary = library.summarize(rows)
    done = sum(r["state"] == "ferdig" for r in rows)
    other = sum(r["state"] in ("feilet", "utløpt", "avbrutt") for r in rows)
    count = summary[0]["n"] if summary else 0
    out = [
        f"<p><b>{done}/{len(rows)}</b> ferdige · {other} feilet, utløpt eller avbrutt · {count}/{len(suite.CASES)} sammenlignbare oppgaver</p>"
    ]
    if summary:
        out.append(
            '<div class="matrix"><table><thead><tr><th>Modell</th><th>Nivå</th><th>Poeng / 100</th><th>Full pott</th><th>Sekunder</th><th>Inn</th><th>Ut</th><th>Sum</th></tr></thead><tbody>'
        )
        for group in summary:
            out.append(f"""<tr><th>{h(group["model"].title())}</th><td>{h(group["level"])}</td>
                <td>{group["score"]:.1f}</td><td>{group["perfect"]}/{group["n"]}</td>
                <td>{group["ms"] / 1000:.1f}</td><td>{amount(group["incoming"])}</td>
                <td>{amount(group["outgoing"])}</td><td>{amount(group["tokens"])}</td></tr>""")
        out.append("</tbody></table></div>")
    out.append(
        "<small>Poeng er snitt per oppgave. Tid og tokens summeres uten køtid. Bare komplette oppgaver med lik tekst og alle valgte nivåer teller i tabellen. Forbruk fra andre kjøringer vises i totaloversikten.</small>"
    )
    for case, (title, _, _) in suite.CASES.items():
        out.append(
            f"<details><summary>{h(title)}</summary><p>{h(suite.prompt(case))}</p>"
        )
        for row in sorted(
            (r for r in rows if r["exercise"] == case),
            key=lambda r: (suite.EFFORTS.index(r["effort"]), r["model"]),
        ):
            m = row["metrics"]
            verdict = row["verdict"]
            label = (
                f"{verdict['score']:g}/100"
                if "score" in verdict
                else verdict.get("error", row["state"])
            )
            elapsed = f"{m['elapsed_ms'] / 1000:.1f} s" if "elapsed_ms" in m else "–"
            out.append(f"""<details><summary>#{row["id"]} · {h(row["model"].title())} · {h(row["effort"])} · {h(label)} · {elapsed}</summary>
                <p>{h(m.get("version", "–"))} · {amount(m.get("input"))} inn · {amount(m.get("output"))} ut</p>""")
            if verdict.get("missed"):
                out.append(f"<p>Manglet · {h(', '.join(verdict['missed']))}</p>")
            out.append(f"<pre>{h(row['result'] or 'Ingen svar ennå')}</pre></details>")
        out.append("</details>")
    return "".join(out)


def panel(db, csrf, catalog):
    latest = db.execute("""SELECT series,min(created) AS stamp FROM codex_jobs WHERE series IS NOT NULL
                       GROUP BY series ORDER BY min(id) DESC LIMIT 3""").fetchall()
    active = db.execute(
        "SELECT 1 FROM codex_jobs WHERE series IS NOT NULL AND state IN ('venter','kjører')"
    ).fetchone()
    available = library.ready(db) and all(
        set(suite.EFFORTS) <= set(catalog.get(k, ())) for k in MODELS
    )
    out = [
        f"""<details id="benchmarks"><summary><b>Testbibliotek · {suite.VERSION}</b></summary>
    <style>#benchmarks .matrix{{overflow:auto}}#benchmarks table{{white-space:nowrap;border-collapse:collapse;text-align:right;width:100%}}
    #benchmarks td,#benchmarks th{{padding:6px 8px;border-bottom:1px solid #cfddd9}}
    #benchmarks tbody tr:nth-child(even){{background:#eef6f3}}
    #benchmarks pre{{white-space:pre-wrap;overflow-wrap:anywhere}}#benchmarks details{{margin:10px 0}}</style>
    <p>Fem faste prøver for Opus, Fable og Astra. Hver modell får samme syntetiske oppgave uten tidligere svar, repo eller fasit. Kjøring bruker abonnementskvote. Fast er av.</p>
    <form method="post" action="/owner"><input type="hidden" name="kind" value="codex"><input type="hidden" name="mode" value="qa">
    <input type="hidden" name="project" value="{library.PROJECT}"><input type="hidden" name="csrf" value="{h(csrf)}">"""
    ]
    if active:
        out.append(
            f'<button name="preference" value="bench/{suite.VERSION}/stop">Stopp ventende prøver</button> <a href="/#benchmarks">Oppdater</a>'
        )
    elif available:
        out.append('<select name="preference" aria-label="Testomfang">')
        for choice in (*suite.EFFORTS, "all"):
            label = (
                "Alle nivåene · 45 kjøringer"
                if choice == "all"
                else f"{choice} · 15 kjøringer"
            )
            out.append(
                f'<option value="bench/{suite.VERSION}/{choice}">{label}</option>'
            )
        out.append("</select><button>Start testserie</button>")
    else:
        out.append(
            "<small>Venter på begge kjørerne med riktig oppgavesett og modelltilgang.</small>"
        )
    out.append("</form>")
    for index, row in enumerate(latest):
        out.append(
            f"<details {'open' if not index else ''}><summary>{h(row['stamp'])} UTC · {h(row['series'])}</summary>"
        )
        out.append(card(library.results(db, row["series"])))
        out.append("</details>")
    if not latest:
        for key, (title, _, _) in suite.CASES.items():
            out.append(
                f"<details><summary>{h(title)}</summary><p>{h(suite.prompt(key))}</p></details>"
            )
    return "".join(out) + "</details>"
