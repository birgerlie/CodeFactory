"""Refresh archived benchmark summaries from measured tokens without any model calls."""

import argparse
import csv
import json
import sys

import model_costs
from runner import suites

from . import library


def build(rows):
    """Return a new report. Keep original runner metrics and CLI estimates untouched."""
    normalized = []
    for raw in rows:
        # The original CF-v1 export predates the trial column. Both suites use
        # Standard mode unless an explicit speed flag is supplied.
        row = {"fast": 0, **raw}
        if row["series"].startswith("cf-v1-"):
            row.setdefault("trial", 1)
        q = model_costs.for_job(row)
        row["pricing"] = q.export() if q else None
        normalized.append(row)
    return {
        "rows": normalized,
        "summary": library.summarize(normalized),
        "by_exercise": {
            key: library.summarize([r for r in normalized if r["exercise"] == key])
            for key in suites.CASES
            if any(r["exercise"] == key for r in normalized)
        },
    }


def summary_csv(report, stream):
    writer = csv.writer(stream, delimiter=";")
    writer.writerow(
        (
            "Modell",
            "Nivå",
            "Forsøk",
            "100 poeng",
            "Priset",
            "Poeng",
            "Sekunder",
            "Tokens inn",
            "Fra cache",
            "Tokens ut",
            "USD totalt",
            "USD per oppdrag",
            "USD per vellykket resultat",
        )
    )
    for group in report["summary"]:
        costs = [group[k] for k in ("cost_usd", "per_job_usd", "per_success_usd")]
        writer.writerow(
            (
                group["model"],
                group["level"],
                group["n"],
                group["perfect"],
                group["priced"],
                str(group["score"]).replace(".", ","),
                f"{group['ms'] / 1000:.3f}".replace(".", ","),
                group["incoming"],
                group["cached"],
                group["outgoing"],
                *(
                    f"{value:.9f}".replace(".", ",") if value is not None else ""
                    for value in costs
                ),
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        action="store_true",
        help="Output only the summary as semicolon-separated CSV",
    )
    args = parser.parse_args()
    archive = json.load(sys.stdin)
    report = build(archive["rows"])
    if args.csv:
        summary_csv(report, sys.stdout)
    else:
        json.dump(
            archive | report, sys.stdout, ensure_ascii=False, indent=2, allow_nan=False
        )
