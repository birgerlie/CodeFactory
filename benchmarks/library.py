"""Submit, check and summarise fixed exercises through the standard role queue."""

import json
import secrets
import statistics
import subprocess
from collections import defaultdict

import model_costs
from runner import suites
from runner.model_runtime import MODELS

from .grading import grade

PROJECT = "birgerlie/CodeFactory"
COLUMNS = (
    ("series", "TEXT"),
    ("exercise", "TEXT"),
    ("verdict", "TEXT"),
    ("trial", "INTEGER NOT NULL DEFAULT 1"),
)


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS benchmark_workers(
        provider TEXT PRIMARY KEY, signature TEXT NOT NULL, seen TEXT NOT NULL)""")


def heartbeat(db, provider, signature):
    ready = signature == suites.signature()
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
            (suites.signature(),),
        )
    }
    return workers == {x[0] for x in MODELS.values()}


def schedule(db, project, route, catalog):
    if project != PROJECT:
        raise ValueError("Feil prosjekt")
    action, version, choice = route.split("/")
    suite = suites.SUITES.get(version)
    if action != "bench" or suite is None:
        raise ValueError("Ukjent versjon")
    if choice == "stop":
        return db.execute("""UPDATE codex_jobs SET state='avbrutt'
            WHERE series IS NOT NULL AND state='venter'""").rowcount
    if choice != "all" and choice not in suites.EFFORTS:
        raise ValueError("Ukjent nivå")
    levels = suites.EFFORTS if choice == "all" else (choice,)
    if not ready(db) or not all(set(levels) <= set(catalog.get(k, ())) for k in MODELS):
        raise ValueError("Kjørere eller modeller mangler")
    if db.execute("""SELECT 1 FROM codex_jobs WHERE series IS NOT NULL
                     AND state IN ('venter','kjører')""").fetchone():
        return 0
    series = suite.VERSION + "-" + secrets.token_hex(8)
    keys = list(MODELS)
    # Rotate cases, effort and Claude ordering to spread warm-up across trials.
    jobs = []
    cases = list(suite.CASES)
    for repeat in range(suite.REPEATS):
        for turn in range(len(levels)):
            for index, case in enumerate(cases[repeat:] + cases[:repeat]):
                name, role, _ = suite.CASES[case]
                level = levels[(turn + index) % len(levels)]
                batch = secrets.token_hex(8)
                for model in (
                    keys if (index + turn + repeat) % 2 == 0 else reversed(keys)
                ):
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
                            repeat + 1,
                        )
                    )
    db.executemany(
        """INSERT INTO codex_jobs(project,mode,focus,provider,model,effort,batch,
                   series,exercise,trial,reason) VALUES(?,?,?,?,?,?,?,?,?,?,'Testbibliotek')""",
        jobs,
    )
    return len(jobs)


def assess(case, body, metadata):
    if metadata.get("prompt") != suites.digest(case):
        return {"error": "Avvikende oppgavetekst"}
    try:
        return grade(case, body)
    except (OSError, subprocess.SubprocessError):
        return {"error": "Kontrollen kunne ikke fullføres"}


def results(db, series):
    rows = []
    for r in db.execute(
        """SELECT id,series,batch,trial,exercise,model,effort,fast,state,metrics,
                            verdict,created,started,result FROM codex_jobs WHERE series=? ORDER BY id""",
        (series,),
    ):
        row = dict(r)
        for field in ("metrics", "verdict"):
            row[field] = json.loads(row[field] or "{}")
        rows.append(row)
    return rows


def series_suite(series):
    return suites.SUITES[series.rsplit("-", 1)[0]]


def costs(items, perfect):
    # Use exactly the same matched attempts as the score. The numerator
    # includes unsuccessful answers even when their score is zero.
    estimates = [model_costs.for_job(r) for r in items]
    values = [q.usd for q in estimates if q is not None]
    complete = bool(values) and len(values) == len(items)
    total = sum(values)
    return {
        "priced": len(values),
        "cost_usd": float(total) if complete else None,
        "per_job_usd": float(total / len(items)) if complete else None,
        "per_success_usd": float(total / perfect) if complete and perfect else None,
    }


def summarize(rows):
    """Exclude a whole task on an incomplete matrix, never just a weak trial."""
    if not rows:
        return []
    series = rows[0]["series"]
    if any(r["series"] != series for r in rows):
        raise ValueError("Blandede serier")
    suite = series_suite(series)
    levels = {r["effort"] for r in rows}
    expected = {
        (model, level, trial)
        for level in levels
        for model in MODELS
        for trial in range(1, suite.REPEATS + 1)
    }
    groups = defaultdict(list)
    cases = defaultdict(list)
    for r in rows:
        cases[r["exercise"]].append(r)
    for case, items in cases.items():
        if (
            case not in suite.CASES
            or len(items) != len(expected)
            or {(r["model"], r["effort"], r["trial"]) for r in items} != expected
        ):
            continue
        if any(
            r["state"] != "ferdig"
            or "score" not in r["verdict"]
            or r["metrics"].get("version") != MODELS[r["model"]][1]
            or r["metrics"].get("prompt") != suites.digest(r["exercise"])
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

        observations = defaultdict(list)
        for r in items:
            observations[r["exercise"]].append(r["verdict"]["score"])
        spreads = [max(scores) - min(scores) for scores in observations.values()]
        perfect = sum(r["verdict"]["score"] == 100 for r in items)
        table.append(
            {
                "model": model,
                "level": level,
                "n": len(items),
                "tasks": len(observations),
                "spread": round(statistics.mean(spreads), 2)
                if suite.REPEATS > 1
                else None,
                "reliable": sum(min(scores) == 100 for scores in observations.values())
                if suite.REPEATS > 1
                else None,
                "score": round(
                    statistics.mean(r["verdict"]["score"] for r in items), 2
                ),
                "perfect": perfect,
                **costs(items, perfect),
                "ms": total("elapsed_ms"),
                "incoming": total("input"),
                "outgoing": total("output"),
                "cached": total("cached"),
                "tokens": total("input") + total("output"),
            }
        )
    return sorted(
        table,
        key=lambda r: (suites.EFFORTS.index(r["level"]), -r["score"], r["tokens"]),
    )


def matched_trials(db, case):
    """Yield only fully comparable trials. Neither answers nor task text are read."""
    suite = next(s for s in suites.SUITES.values() if case in s.CASES)
    expected = len(MODELS) * len(suites.EFFORTS) * suite.REPEATS
    batches = db.execute(
        """SELECT series FROM codex_jobs
        WHERE project=? AND exercise=? AND series GLOB ?
        GROUP BY series HAVING count(*)=? AND count(DISTINCT effort)=?
        ORDER BY max(id) DESC LIMIT 12""",
        (PROJECT, case, suite.VERSION + "-*", expected, len(suites.EFFORTS)),
    )
    accepted = 0
    for (series,) in batches:
        if series.rsplit("-", 1)[0] != suite.VERSION:
            continue
        rows = []
        for row in db.execute(
            """SELECT series,exercise,trial,mode,model,provider,effort,fast,
            state,metrics,verdict,started,created FROM codex_jobs
            WHERE project=? AND series=? AND exercise=? ORDER BY id""",
            (PROJECT, series, case),
        ):
            item = dict(row)
            for key in ("metrics", "verdict"):
                item[key] = json.loads(item[key] or "{}")
            rows.append(item)
        if any(
            r["fast"] != 0
            or r["mode"] != suite.CASES[case][1]
            or r["model"] not in MODELS
            or r["provider"] != MODELS[r["model"]][0]
            or r["effort"] not in suites.EFFORTS
            or type(r["verdict"].get("score")) not in (int, float)
            or not 0 <= r["verdict"]["score"] <= 100
            or r["metrics"].get("elapsed_ms", 0) <= 0
            or model_costs.for_job(r) is None
            for r in rows
        ):
            continue
        if len(summarize(rows)) != len(MODELS) * len(suites.EFFORTS):
            continue
        yield rows
        accepted += 1
        if accepted == 3:
            return
