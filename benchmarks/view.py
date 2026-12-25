"""Owner-only controls and scorecards for the fixed model library."""

from html import escape as h

import model_costs
from runner import suite_p1, suite_v1, suites
from runner.model_runtime import MODELS

from . import library


def amount(value):
    return "–" if value is None else f"{value:,}".replace(",", " ")


def card(rows):
    suite = library.series_suite(rows[0]["series"])
    summary = library.summarize(rows)
    done = sum(r["state"] == "ferdig" for r in rows)
    other = sum(r["state"] in ("feilet", "utløpt", "avbrutt") for r in rows)
    count = summary[0]["tasks"] if summary else 0
    out = [
        f"<p><b>{done}/{len(rows)}</b> ferdige · {other} feilet, utløpt eller avbrutt · {count}/{len(suite.CASES)} sammenlignbare oppgaver</p>"
    ]
    if summary:
        repeated = suite.REPEATS > 1
        stability = "<th>Spenn</th><th>3 av 3 perfekte</th>" if repeated else ""
        out.append(
            f'<div class="matrix"><table><thead><tr><th>Modell</th><th>Nivå</th><th>Poeng / 100</th><th>Full pott</th><th>USD/oppdrag</th><th>USD/vellykket</th><th>USD totalt</th>{stability}<th>Sekunder</th><th>Inn</th><th>Ut</th><th>Sum</th></tr></thead><tbody>'
        )
        for group in summary:
            extra = (
                f"<td>{group['spread']:.2f}</td><td>{group['reliable']}/{group['tasks']}</td>"
                if repeated
                else ""
            )
            out.append(f"""<tr><th>{h(group["model"].title())}</th><td>{h(group["level"])}</td>
                <td>{group["score"]:.1f}</td><td>{group["perfect"]}/{group["n"]}</td>
                <td>{model_costs.usd(group["per_job_usd"])}</td>
                <td>{model_costs.usd(group["per_success_usd"])}</td>
                <td>{model_costs.usd(group["cost_usd"])}</td>{extra}
                <td>{group["ms"] / 1000:.1f}</td><td>{amount(group["incoming"])}</td>
                <td>{amount(group["outgoing"])}</td><td>{amount(group["tokens"])}</td></tr>""")
        out.append("</tbody></table></div>")
        out.append(
            "<p><b>Estimert kostnad i USD</b> · Summen for alle sammenlignbare forsøk deles på antall forsøk eller på antall svar med 100 poeng. Strek betyr at prisgrunnlaget mangler eller at ingen svar fikk full pott. Se API-prisene under Modellvalg og forbruk. Abonnementsbetaling er ukjent.</p>"
        )
    out.append(
        "<small>Poeng er snitt per oppgave. Tid og tokens summeres uten køtid. Bare komplette oppgaver med lik tekst og alle valgte nivåer teller i tabellen. Forbruk fra andre kjøringer vises i totaloversikten.</small>"
    )
    if suite.REPEATS > 1:
        out.append(
            "<p>Spenn er forskjellen mellom beste og svakeste poengsum i tre forsøk, i snitt per oppgave. Lavere er jevnere. Siste stabilitetsmål teller oppgaver med full pott i alle tre forsøk.</p>"
        )
    for case, (title, _, _) in suite.CASES.items():
        out.append(
            f"<details><summary>{h(title)}</summary><p>{h(suites.prompt(case))}</p>"
        )
        for row in sorted(
            (r for r in rows if r["exercise"] == case),
            key=lambda r: (suites.EFFORTS.index(r["effort"]), r["model"], r["trial"]),
        ):
            m = row["metrics"]
            verdict = row["verdict"]
            label = (
                f"{verdict['score']:g}/100"
                if "score" in verdict
                else verdict.get("error", row["state"])
            )
            elapsed = f"{m['elapsed_ms'] / 1000:.1f} s" if "elapsed_ms" in m else "–"
            quote = model_costs.for_job(row)
            estimate = f"USD {model_costs.usd(quote.usd)}" if quote else "USD –"
            out.append(f"""<details><summary>#{row["id"]} · {h(row["model"].title())} · {h(row["effort"])} · forsøk {row["trial"]} · {h(label)} · {elapsed} · {estimate}</summary>
                <p>{h(m.get("version", "–"))} · {amount(m.get("input"))} inn · {amount(m.get("output"))} ut</p>""")
            if quote:
                out.append(
                    f"<small>API-estimat {quote.card} i USD · ordinær input {model_costs.usd(quote.ordinary)} · cachetreff {model_costs.usd(quote.cached)} · skriving {model_costs.usd(quote.write)} · output {model_costs.usd(quote.output)}</small>"
                )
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
        set(suites.EFFORTS) <= set(catalog.get(k, ())) for k in MODELS
    )
    out = [
        f"""<details id="benchmarks"><summary><b>Testbibliotek · {suite_v1.VERSION} og {suite_p1.VERSION}</b></summary>
    <style>#benchmarks .matrix{{overflow:auto}}#benchmarks table{{white-space:nowrap;border-collapse:collapse;text-align:right;width:100%}}
    #benchmarks td,#benchmarks th{{padding:6px 8px;border-bottom:1px solid #cfddd9}}
    #benchmarks tbody tr:nth-child(even){{background:#eef6f3}}
    #benchmarks pre,#benchmarks p{{white-space:pre-wrap;overflow-wrap:anywhere}}#benchmarks select{{max-width:100%}}#benchmarks details{{margin:10px 0}}</style>
    <p>CF-v1 har fem oppgaver med ett forsøk. P1 har tre oppgaver med tre forsøk hver for Opus, Fable og Astra. Hver modell får samme syntetiske oppgave uten tidligere svar, repo eller fasit. Kjøring bruker abonnementskvote. Fast er av.</p>
    <form method="post" action="/owner"><input type="hidden" name="kind" value="codex"><input type="hidden" name="mode" value="qa">
    <input type="hidden" name="project" value="{library.PROJECT}"><input type="hidden" name="csrf" value="{h(csrf)}">"""
    ]
    if active:
        out.append(
            f'<button name="preference" value="bench/{suite_v1.VERSION}/stop">Stopp ventende prøver</button> <a href="/#benchmarks">Oppdater</a>'
        )
    elif available:
        out.append('<select name="preference" aria-label="Testomfang">')
        for suite in suites.SUITES.values():
            for choice in (*suites.EFFORTS, "all"):
                label = "Alle nivåene" if choice == "all" else choice
                count = (
                    len(suite.CASES)
                    * len(MODELS)
                    * suite.REPEATS
                    * (len(suites.EFFORTS) if choice == "all" else 1)
                )
                out.append(
                    f'<option value="bench/{suite.VERSION}/{choice}">{suite.VERSION} · {label} · {count} kjøringer</option>'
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
        for key, (title, _, _) in suites.CASES.items():
            out.append(
                f"<details><summary>{h(title)}</summary><p>{h(suites.prompt(key))}</p></details>"
            )
    return "".join(out) + "</details>"
