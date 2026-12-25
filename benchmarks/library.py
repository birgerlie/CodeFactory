"""Submit, check and summarise fixed exercises through the standard role queue."""

import json
import secrets
import statistics
import subprocess
from collections import defaultdict

from runner import suite_v1 as suite
from runner.model_runtime import MODELS

from .grading import grade

PROJECT = "birgerlie/CodeFactory"
COLUMNS = (("series", "TEXT"), ("exercise", "TEXT"), ("verdict", "TEXT"))


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS benchmark_workers(
        provider TEXT PRIMARY KEY, signature TEXT NOT NULL, seen TEXT NOT NULL)""")


def heartbeat(db, provider, signature):
    ready = signature == suite.signature()
    db.execute(
        "INSERT OR REPLACE INTO benchmark_workers VALUES(?,?,CURRENT_TIMESTAMP)",
        (provider, signature if ready else ""),
    )
    return int(ready)


def ready(db):
    workers = {
        r[0]
        for r in db.execute(
            """SELECT provider FROM benchmark_workers
        WHERE signature=? AND seen>=datetime('now','-2 minutes')""",
            (suite.signature(),),
        )
    }
    return workers == {x[0] for x in MODELS.values()}


def schedule(db, project, route, catalog):
    if project != PROJECT:
        raise ValueError("Feil prosjekt")
    action, version, choice = route.split("/")
    if action != "bench" or version != suite.VERSION:
        raise ValueError("Ukjent versjon")
    if choice == "stop":
        return db.execute("""UPDATE codex_jobs SET state='avbrutt'
            WHERE series IS NOT NULL AND state='venter'""").rowcount
    if choice != "all" and choice not in suite.EFFORTS:
        raise ValueError("Ukjent nivå")
    levels = suite.EFFORTS if choice == "all" else (choice,)
    if not ready(db) or not all(set(levels) <= set(catalog.get(k, ())) for k in MODELS):
        raise ValueError("Kjørere eller modeller mangler")
    if db.execute("""SELECT 1 FROM codex_jobs WHERE series IS NOT NULL
                     AND state IN ('venter','kjører')""").fetchone():
        return 0
    series = suite.VERSION + "-" + secrets.token_hex(8)
    keys = list(MODELS)
    # Rotate effort and alternate Claude model order across tasks.
    jobs = []
    for turn in range(len(levels)):
        for index, (case, (name, role, _)) in enumerate(suite.CASES.items()):
            level = levels[(turn + index) % len(levels)]
            batch = secrets.token_hex(8)
            for model in keys if (index + turn) % 2 == 0 else reversed(keys):
                jobs.append(
                    (
                        project,
                        role,
                        name,
                        MODELS[model][0],
                        model,
                        level,
                        batch,
                        series,
                        case,
                    )
                )
    db.executemany(
        """INSERT INTO codex_jobs(project,mode,focus,provider,model,effort,batch,
                   series,exercise,reason) VALUES(?,?,?,?,?,?,?,?,?,'Testbibliotek')""",
        jobs,
    )
    return len(jobs)


def assess(case, body, metadata):
    if metadata.get("prompt") != suite.digest(case):
        return {"error": "Avvikende oppgavetekst"}
    try:
        return grade(case, body)
    except (OSError, subprocess.SubprocessError):
        return {"error": "Kontrollen kunne ikke fullføres"}


def results(db, series):
    rows = []
    for r in db.execute(
        """SELECT id,series,batch,exercise,model,effort,state,metrics,
                            verdict,created,started,result FROM codex_jobs WHERE series=? ORDER BY id""",
        (series,),
    ):
        row = dict(r)
        for field in ("metrics", "verdict"):
            row[field] = json.loads(row[field] or "{}")
        rows.append(row)
    return rows


def summarize(rows):
    """Only aggregate a case if every model and requested level is represented."""
    levels = {r["effort"] for r in rows}
    expected = {(model, level) for level in levels for model in MODELS}
    groups = defaultdict(list)
    cases = defaultdict(list)
    for r in rows:
        cases[r["exercise"]].append(r)
    for items in cases.values():
        if (
            len(items) != len(expected)
            or {(r["model"], r["effort"]) for r in items} != expected
        ):
            continue
        if any(
            r["state"] != "ferdig"
            or "score" not in r["verdict"]
            or r["metrics"].get("version") != MODELS[r["model"]][1]
            or r["metrics"].get("prompt") != suite.digest(r["exercise"])
            or not all(k in r["metrics"] for k in ("input", "output", "elapsed_ms"))
            for r in items
        ):
            continue
        for r in items:
            groups[r["model"], r["effort"]].append(r)
    table = []
    for (model, level), items in groups.items():

        def total(k, items=items):
            return (
                sum(r["metrics"][k] for r in items)
                if all(k in r["metrics"] for r in items)
                else None
            )

        table.append(
            {
                "model": model,
                "level": level,
                "n": len(items),
                "score": round(
                    statistics.mean(r["verdict"]["score"] for r in items), 2
                ),
                "perfect": sum(r["verdict"]["score"] == 100 for r in items),
                "ms": total("elapsed_ms"),
                "incoming": total("input"),
                "outgoing": total("output"),
                "cached": total("cached"),
                "tokens": total("input") + total("output"),
            }
        )
    return sorted(
        table, key=lambda r: (suite.EFFORTS.index(r["level"]), -r["score"], r["tokens"])
    )
