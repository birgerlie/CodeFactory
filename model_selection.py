"""Deterministic model and effort selection. No response text or additional model calls."""

import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, replace

import model_costs
import model_learning as learning
from benchmarks import library
from runner import suites
from runner.model_runtime import MODELS

ROUTE = "model/auto/auto"
PREVIEW = "model/preview/auto"
LEVELS = suites.EFFORTS
# Use one exercise per decision. Do not blend unrelated tasks or grading scales.
SIGNALS = (
    (
        "review",
        r"kodegjennomgang|kodegransk|code review|review (?:this |the )?(?:pr|pull request)",
    ),
    (
        "qa",
        r"testdesign|testplan|testtilfell|test cases|skriv (?:en |nye )?test|write tests",
    ),
    ("replay", r"feilsøk|debug|diagnost|spor (?:en |ei )?kø"),
    (
        "ports",
        r"arkitektur|architectur|\bsolid\b|avhengighetsinjek|dependency injection|modulgrens|interface segregation",
    ),
    ("routing", r"refaktor|refactor|bevar (?:eksisterende )?oppførsel|uten regresjon"),
    ("recovery", r"\b(?:sql|sqlite|postgresql|postgres)\b|spørring|databasequery"),
)
ROLE_CASES = {
    "architect": "ports",
    "refactor": "routing",
    "qa": "qa",
    "review": "review",
}
TECHNICAL = {"backend", "frontend", "principal", "database", "ops", *ROLE_CASES}
HIGH_ROLES = {"security", "release"}
MEDIUM_ROLES = {"architect", "database", "principal"}
MIN_RUNS = 3
MIN_QUALITY = 95
QUALITY_GAP = 2
POINTS_PER_STAR = 100 / 5


class Unavailable(ValueError):
    """No live subscription model can meet the minimum effort."""


@dataclass(frozen=True)
class Task:
    role: str
    case: str | None
    floor: str
    preferred: str
    level: str
    risk: bool

    @property
    def context(self):
        text = f"Automatisk · {self.role} · {self.name} · minst {self.floor}"
        return text + (" (risiko)" if self.risk else "")

    @property
    def name(self):
        if not self.case:
            return "Liten tekstendring" if self.level == "low" else "Rolleoppgave"
        version = next(
            v for v, suite in suites.SUITES.items() if self.case in suite.CASES
        )
        return f"{version} · {suites.CASES[self.case][0]}"


def classify(role, focus, default, level, risk, simple):
    case = None
    if role in TECHNICAL and not simple:
        case = next(
            (k for k, pattern in SIGNALS if re.search(pattern, focus.casefold())),
            ROLE_CASES.get(role),
        )
    floor = (
        "high"
        if risk or role in HIGH_ROLES
        else "medium"
        if role in MEDIUM_ROLES and not simple
        else "low"
    )
    return Task(role, case, floor, default, level, risk)


@dataclass(frozen=True)
class Candidate:
    model: str
    level: str
    n: int
    quality: float
    spread: float
    perfect: int
    seconds: float
    per_success: float | None

    @property
    def stability(self):
        # Equal credit for repeatability and the fraction of full passes.
        return (100 - self.spread + 100 * self.perfect / self.n) / 2


@dataclass(frozen=True)
class Decision:
    model: str
    level: str
    reason: str
    ranking: tuple[tuple[float, Candidate], ...] = ()
    history: tuple[learning.Experience, ...] = ()
    learned: bool = False


def evidence(db, case):
    """Pool at most three complete, version-matched matrices of this exercise."""
    if not case:
        return []
    by_pair = defaultdict(list)
    for rows in library.matched_trials(db, case):
        for row in rows:
            by_pair[row["model"], row["effort"]].append(row)
    candidates = []
    for (model, level), items in by_pair.items():
        scores = [r["verdict"]["score"] for r in items]
        perfect = scores.count(100)
        price = model_costs.summarize(items, perfect)["per_success_usd"]
        # With zero passes, USD per success is undefined. Keep the failed trial
        # in the evidence so local ratings cannot turn it into an untested option.
        if len(scores) < MIN_RUNS:
            continue
        candidates.append(
            Candidate(
                model,
                level,
                len(items),
                statistics.mean(scores),
                max(scores) - min(scores),
                perfect,
                statistics.mean(r["metrics"]["elapsed_ms"] for r in items) / 1000,
                price,
            )
        )
    return candidates


def allowed(task, catalog):
    levels = LEVELS[LEVELS.index(task.floor) :]
    return [(k, l) for k in MODELS for l in levels if l in catalog.get(k, ())]


def rank(task, options, candidates):
    """Screen for quality first. Normalize time and price only among eligible choices."""
    peers = [
        c
        for c in candidates
        if (c.model, c.level) in options
        and c.n >= MIN_RUNS
        and c.quality >= MIN_QUALITY
        and c.perfect * 3 >= 2 * c.n
        and c.seconds > 0
        and c.per_success is not None
        and c.per_success > 0
    ]
    if not peers:
        return ()
    best = max(c.quality for c in peers)
    peers = [c for c in peers if c.quality >= best - QUALITY_GAP]
    return score(task, peers)


def score(task, peers):
    fastest = min(c.seconds for c in peers)
    cheapest = min(c.per_success for c in peers)

    def value(c):
        return (
            0.45 * c.quality
            + 0.25 * c.stability
            + 15 * fastest / c.seconds
            + 15 * cheapest / c.per_success
        )

    return tuple(
        sorted(
            ((value(c), c) for c in peers),
            key=lambda p: (
                -p[0],
                p[1].model != task.preferred,
                p[1].level != task.level,
                p[1].per_success,
                p[1].seconds,
                p[1].model,
                LEVELS.index(p[1].level),
            ),
        )
    )


def baseline(task, options, candidates):
    if not options:
        raise Unavailable(
            f"Ingen tilgjengelig abonnementsmodell med minst {task.floor} for {task.role}."
        )
    ranking = rank(task, options, candidates)
    context = task.context
    if ranking:
        value, c = ranking[0]
        reason = (
            f"{context} · {value:.2f} valgpoeng · {c.quality:.2f}/100 · spenn {c.spread:.2f} · "
            f"{c.perfect}/{c.n} full pott · {c.seconds:.1f} s i snitt · USD {c.per_success:.5f} per vellykket"
        )
        return Decision(c.model, c.level, reason, ranking)
    # Preserve the preferred level if another provider can supply it. Never
    # silently go below the risk floor or use Fast, max or paid API fallback.
    target = LEVELS.index(task.level)
    model, level = min(
        options,
        key=lambda pair: (
            abs(LEVELS.index(pair[1]) - target),
            pair[0] != task.preferred,
            -LEVELS.index(pair[1]),
        ),
    )
    why = (
        "Ingen relevant test"
        if not task.case
        else "Utilstrekkelige sammenlignbare målinger eller kvalitet"
    )
    source = (
        "rolleprofil"
        if (model, level) == (task.preferred, task.level)
        else "tilgjengelig reserve"
    )
    return Decision(model, level, f"{context} · {why} · {source}")


def choose(task, catalog, candidates, history=()):
    options = allowed(task, catalog)
    original = baseline(task, options, candidates)
    # Preserve the benchmark quality screen and risk floor before consulting feedback.
    pool = [(c.model, c.level) for _, c in original.ranking] or options
    relevant = tuple(item for item in history if item.pair in pool)
    if not relevant:
        return original
    if not original.ranking and any(
        (c.model, c.level) in options and c.n >= MIN_RUNS for c in candidates
    ):
        # All measured options failed the quality screen. Keep the existing safe fallback.
        return replace(
            original,
            history=relevant,
            reason=original.reason
            + " · Ingen kvalifiserte testresultater. Prosjekterfaring er satt på vent.",
        )
    weak = {item.pair for item in relevant if item.weak}
    remaining = [pair for pair in pool if pair not in weak]
    if not remaining:
        return replace(
            original,
            history=relevant,
            reason=original.reason
            + " · Lav nytte for alle kvalifiserte valg. Vurder manuelt valg.",
        )
    notes = []
    if weak:
        notes.append(
            "Lav nytte i prosjektet for "
            + ", ".join(f"{key.title()} {level}" for key, level in sorted(weak))
        )
    local = [
        Candidate(
            x.model,
            x.level,
            x.n,
            x.average * POINTS_PER_STAR,
            x.spread * POINTS_PER_STAR,
            x.useful,
            x.seconds,
            x.per_success,
        )
        for x in relevant
        if x.can_rank
    ]
    # Changing a benchmark winner requires experience with that winner too.
    measured = {(c.model, c.level) for c in local}
    if local and (
        not original.ranking or (original.model, original.level) in measured | weak
    ):
        best = max(c.quality for c in local)
        ranking = score(
            task,
            [
                c
                for c in local
                if c.quality >= best - learning.UTILITY_GAP * POINTS_PER_STAR
            ],
        )
        value, c = ranking[0]
        notes.append(f"Utgangspunkt {original.model.title()} {original.level}")
        reason = (
            f"{task.context} · Prosjekterfaring · {c.quality / POINTS_PER_STAR:.2f}/5 · {c.perfect}/{c.n} nyttige"
            f" · {c.seconds:.1f} s i snitt · USD {c.per_success:.5f} per nyttig svar"
            f" · {value:.2f} valgpoeng · " + " · ".join(notes)
        )
        return Decision(c.model, c.level, reason, ranking, relevant, True)
    current = baseline(task, remaining, candidates) if weak else original
    if not local and not weak:
        notes.append("Samler prosjekterfaring · for få komplette vurderinger")
    elif local:
        notes.append("Mangler sammenlignbar prosjekterfaring for testvinneren")
    return replace(
        current, history=relevant, reason=current.reason + " · " + " · ".join(notes)
    )
