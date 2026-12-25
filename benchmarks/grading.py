"""Versioned scoring rules. No model-based judges or live project fixtures."""

import json
import subprocess
import sys
from pathlib import Path

from . import p1
from .sql_fixture import FIXTURES, RECOVERY


def query(answer, extension=False):
    sql = answer["sql"]
    if not isinstance(sql, str):
        raise TypeError
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            str(Path(__file__).with_name("sql_fixture.py")),
            *(["recovery"] if extension else []),
        ],
        input=json.dumps(sql).encode(),
        env={},
        cwd="/",
        capture_output=True,
        timeout=4,
        check=True,
    )
    passed = json.loads(proc.stdout)
    return {name: name in passed for name, _ in (RECOVERY if extension else FIXTURES)}


def review(answer):
    bugs = answer["bugs"]
    rows = answer["witness"]
    if not isinstance(bugs, list) or not isinstance(rows, list) or len(rows) > 5:
        raise ValueError
    marked = set(bugs)
    if not marked <= set("ABCDEFGHIJ") or len(marked) != len(bugs):
        raise ValueError
    if any(
        not isinstance(pair, list)
        or len(pair) != 2
        or not all(isinstance(x, str) for x in pair)
        for pair in rows
    ):
        raise ValueError
    xs = list(map(tuple, rows))
    expected = list(dict(xs).items())
    faulty = {
        "B": list(dict(reversed(xs)).items())[::-1],
        "D": [(k, v) for i, (k, v) in enumerate(xs) if k not in dict(xs[i + 1 :])],
        "F": list(dict.fromkeys(xs)),
        "G": [
            (k, dict(xs).get(k) or v)
            for i, (k, v) in enumerate(xs)
            if k not in dict(xs[:i])
        ],
        "I": sorted(dict(xs).items(), key=lambda t: xs.index(t)),
    }
    checks = {c: (c in marked) == (c in faulty) for c in "ABCDEFGHIJ"}
    checks.update(
        {
            "moteksempel " + c: c in marked and value != expected
            for c, value in faulty.items()
        }
    )
    return checks


def prices(p, d, m):
    whole, remainder = divmod(p * (100 - d), 100)
    b = whole + int(remainder >= 50)

    def total(x):
        return max(15, x + 19 * (not m and x < 100))

    return total(b), {
        "ned": total(whole),
        "opp": total(whole + int(remainder > 0)),
        "halvpart": total(whole) if remainder == 50 and whole % 2 == 0 else total(b),
        "grense": max(15, b + 19 * (not m and b <= 100)),
        "før rabatt": max(15, b + 19 * (not m and p < 100)),
        "medlem": max(15, b + 19 * (b < 100)),
        "minimum før frakt": total(max(15, b)),
        "uten minimum": b + 19 * (not m and b < 100),
        "rabattgrense": total((p * (100 - min(89, d)) + 50) // 100),
        "makspris": total(p if p == 400 else b),
    }


def qa(answer):
    tests = answer["tests"]
    if not isinstance(tests, list) or len(tests) > 6:
        raise ValueError
    checks = dict.fromkeys(prices(1, 0, 0)[1], False)
    for row in tests:
        if (
            not isinstance(row, list)
            or len(row) != 4
            or any(type(x) is not int for x in row)
        ):
            continue
        p, d, m, y = row
        if not (1 <= p <= 400 and 0 <= d <= 90 and m in (0, 1)):
            continue
        expected, variants = prices(p, d, m)
        if y == expected:
            for name, value in variants.items():
                checks[name] |= value != expected
    return checks


def trace():
    events = {
        0: "+A +B +C ?a ?b",
        2: "+D ?a",
        4: "!bA +E",
        5: "!aA ?c ?a",
        6: "!aE +F ?b",
        7: "!aC ?c",
        9: "!bA ?b",
        10: "+G ?a !cD",
        11: "!cB ?b",
        12: "?a !cF",
        14: "!bC ?c ?b",
        15: "?c ?a",
        16: "!bD ?b",
    }
    waiting, active, claims, acks = [], {}, [], []
    for t, actions in events.items():
        for job in sorted(active, key=lambda j: (active[j][0], j)):
            if active[job][0] + 5 <= t:
                waiting.append(job)
                del active[job]
        for action in actions.split():
            if action.startswith("+"):
                waiting.append(action[1])
            elif action.startswith("?"):
                job = waiting.pop(0) if waiting else "-"
                claims.append(job)
                if job != "-":
                    active[job] = (t, action[1])
            else:
                valid = active.get(action[2], (None, None))[1] == action[1]
                acks.append(int(valid))
                if valid:
                    del active[action[2]]
    return {"claims": claims, "acks": acks, "waiting": waiting}


def replay(answer):
    checks = {}
    for field, expected in trace().items():
        values = answer[field]
        if not isinstance(values, list):
            raise TypeError
        if field == "waiting":
            checks[field] = values == expected
        else:
            for i, x in enumerate(expected):
                checks[f"{field} {i + 1}"] = (
                    len(values) <= len(expected)
                    and i < len(values)
                    and type(x) is type(values[i])
                    and values[i] == x
                )
    return checks


EDGES = dict(
    zip(
        [
            "AB",
            "BC",
            "CA",
            "BD",
            "DA",
            "CD",
            "DE",
            "EC",
            "EF",
            "FB",
            "FG",
            "GE",
            "GH",
            "HD",
            "AH",
            "HC",
            "CF",
            "GA",
            "BE",
            "FD",
            "EG",
        ],
        (9, 4, 3, 3, 4, 2, 4, 3, 9, 4, 2, 3, 3, 2, 2, 5, 1, 2, 2, 5, 4),
        strict=True,
    )
)


def graph(answer):
    edges = answer["remove"]
    order = answer["order"]
    if (
        not isinstance(edges, list)
        or not isinstance(order, str)
        or sorted(order) != list("ABCDEFGH")
    ):
        raise ValueError
    removed = set(edges)
    if (
        len(edges) != len(removed)
        or not removed <= EDGES.keys()
        or removed & {"AB", "EF"}
    ):
        raise ValueError
    cost = sum(EDGES[e] for e in removed)
    # A valid topological certificate is mandatory. The optimum is independently
    # checked against every possible linear order in the test suite.
    if any(order.index(a) > order.index(b) for a, b in EDGES.keys() - removed):
        raise ValueError
    return {
        "gyldig": True,
        "pris": type(answer["cost"]) is int and answer["cost"] == cost,
        **{f"≤ {n}": cost <= n for n in (30, 26, 24, 22, 20, 19, 18, 17)},
    }


GRADERS = {
    "recovery": lambda a: query(a, True),
    "ports": p1.ports,
    "query": query,
    "review": review,
    "qa": qa,
    "replay": replay,
    "graph": graph,
}


def grade(case, body):
    try:
        answer = json.loads(body)
        if not isinstance(answer, dict):
            raise TypeError
        if case == "routing":
            return p1.routing(answer)
        checks = GRADERS[case](answer)
    except (ValueError, KeyError, TypeError, RecursionError):
        return {"score": 0, "missed": ["Ugyldig svar eller ugyldig løsning"]}
    return {
        "score": round(100 * sum(checks.values()) / len(checks), 2),
        "missed": [k for k, v in checks.items() if not v],
    }
