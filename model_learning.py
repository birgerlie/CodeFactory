"""Owner feedback for normal project jobs. Rebuild from the queue so edits replace votes."""

import json
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass

from benchmarks import library
from runner import suites
from runner.model_runtime import MODELS

MIN_JOBS = 3
WINDOW_DAYS = 90
MAX_PER_PAIR = 20
USEFUL = 4
UTILITY_GAP = 0.25


@dataclass(frozen=True)
class Experience:
    model: str
    level: str
    n: int
    average: float
    spread: int
    useful: int
    seconds: float | None
    per_success: float | None

    @property
    def pair(self):
        return self.model, self.level

    @property
    def weak(self):
        return self.n >= MIN_JOBS and (
            self.average < USEFUL or self.useful * 3 < 2 * self.n
        )

    @property
    def can_rank(self):
        return (
            self.n >= MIN_JOBS
            and not self.weak
            and bool(self.seconds and self.per_success)
        )

    @property
    def status(self):
        if self.n < MIN_JOBS:
            return f"Samler data · {self.n}/{MIN_JOBS}"
        if self.weak:
            return "Lav nytte"
        if not self.can_rank:
            return "Mangler tid eller pris"
        return "Nok data"


def summarize(pair, items):
    ratings = [row["rating"] for row in items]
    useful = sum(score >= USEFUL for score in ratings)
    times = [row["metrics"].get("elapsed_ms") for row in items]
    seconds = None
    if all(type(t) is int and 0 < t < 10**12 for t in times):
        seconds = statistics.mean(times) / 1000
    return Experience(
        *pair,
        len(items),
        statistics.mean(ratings),
        max(ratings) - min(ratings),
        useful,
        seconds,
        library.costs(items, useful)["per_success_usd"],
    )


def jobs(db, project=None, role=None):
    """Read only run metadata and task input. Exclude comparisons, tests and API jobs."""
    rows = db.execute(
        """SELECT id,project,mode,focus,model,effort,provider,used,rating,started,metrics
        FROM codex_jobs WHERE (? IS NULL OR (project=? AND mode=?))
        AND state='ferdig' AND series IS NULL AND exercise IS NULL
        AND batch IS NULL AND discussion IS NULL AND model IS NOT NULL
        AND fast=0 AND preference='auto'
        AND started BETWEEN datetime('now', ?) AND CURRENT_TIMESTAMP
        ORDER BY id DESC""",
        (project, project, role, f"-{WINDOW_DAYS} days"),
    )
    for row in rows:
        model = row["model"]
        if model not in MODELS or row["effort"] not in suites.EFFORTS:
            continue
        provider, version = MODELS[model]
        if row["provider"] != provider or row["used"] != (
            "Claude" if provider == "claude" else "ChatGPT"
        ):
            continue
        try:
            metrics = json.loads(row["metrics"] or "{}")
        except (TypeError, ValueError):
            continue
        if (
            not isinstance(metrics, dict)
            or metrics.get("version") != version
            or metrics.get("source") not in ("reported", "cli")
            or not isinstance(metrics.get("prompt"), str)
            or not re.fullmatch("[a-f0-9]{64}", metrics["prompt"])
        ):
            continue
        yield dict(row, metrics=metrics)


def profiles(rows, classify):
    """Most recent distinct rated inputs per project, task, model and effort."""
    groups = defaultdict(list)
    seen = set()
    for row in rows:
        if type(row["rating"]) is not int or not 1 <= row["rating"] <= 5:
            continue
        focus = row["focus"] or ""
        task = classify(row["mode"], focus)
        key = row["project"], task, (row["model"], row["effort"])
        if len(groups[key]) >= MAX_PER_PAIR:
            continue
        # Refreshed project context can change the prompt for the same explicit task.
        prompt = key, row["metrics"]["prompt"]
        subject = key, " ".join(focus.casefold().split()) or row["metrics"]["prompt"]
        if prompt in seen or subject in seen:
            continue
        seen.update((prompt, subject))
        groups[key].append({k: row[k] for k in ("metrics", "rating", "started")})
    for (project, task, pair), items in groups.items():
        yield project, task, summarize(pair, items)


def evidence(db, project, task, classify):
    if not project:
        return ()
    rows = jobs(db, project, task.role)
    return tuple(item for _, group, item in profiles(rows, classify) if group == task)
