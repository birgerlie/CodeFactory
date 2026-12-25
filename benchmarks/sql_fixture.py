"""Grade one SQLite SELECT in a short-lived process with synthetic data only."""

import json
import sqlite3
import sys
from contextlib import closing

# Each fixture has all three known projects, including empty projects.
FIXTURES = (
    ("ingen kjøringer", []),
    ("suksess og null", [(1, "B", "x", 1, "ok", 0), (2, "A", "x", 1, "ok", 10)]),
    ("bare feil", [(1, "A", "x", 1, "failed", 17)]),
    ("nyere feil", [(1, "A", "x", 1, "ok", 10), (2, "A", "x", 2, "failed", 5)]),
    ("samme forsøk", [(8, "B", "x", 2, "ok", 9), (3, "B", "x", 2, "ok", 11)]),
    ("forsøk foran id", [(8, "C", "t", 1, "ok", 40), (3, "C", "t", 2, "ok", 20)]),
    ("lik sum, ulike oppgaver", [(1, "B", "a", 1, "ok", 8), (2, "B", "b", 1, "ok", 8)]),
    ("ukjent prosjekt", [(1, "D", "x", 7, "ok", 7), (2, "A", "y", 1, "ok", 9)]),
    (
        "nye forsøk",
        [
            (1, "C", "k", 1, "failed", 20),
            (2, "C", "k", 2, "ok", 5),
            (3, "C", "k", 3, "ok", 9),
        ],
    ),
    (
        "blandet",
        [
            (1, "A", "k", 4, "ok", 3),
            (2, "A", "k", 4, "failed", 4),
            (3, "B", "k", 1, "ok", 12),
            (4, "B", "t", 1, "ok", 6),
            (5, "C", "k", 2, "ok", 17),
            (6, "C", "k", 1, "ok", 14),
        ],
    ),
)


def expected(rows):
    latest = {}
    for rid, project, task, attempt, state, tokens in rows:
        key = (project, task)
        latest[key] = max(latest.get(key, ()), (attempt, rid, state, tokens))
    result = []
    for name in "ABC":
        values = [
            t
            for (project, _), (_, _, state, t) in latest.items()
            if name == project and state == "ok"
        ]
        result.append((name, len(values), sum(values)))
    return result


# An independent extension of the same reports.py schema. Fixtures include
# retractions within an attempt, interleaved tasks and repeated recoveries.
RECOVERY = FIXTURES + (
    (
        "forrige suksess",
        [
            (1, "A", "x", 1, "failed", 7),
            (2, "A", "x", 2, "ok", 2),
            (3, "A", "x", 3, "ok", 1),
        ],
    ),
    (
        "siste episode",
        [
            (1, "A", "x", 1, "failed", 2),
            (2, "A", "x", 2, "ok", 2),
            (3, "A", "x", 5, "failed", 9),
            (4, "A", "x", 9, "ok", 2),
        ],
    ),
    ("null token ved feil", [(3, "B", "z", 1, "failed", 0), (2, "B", "z", 4, "ok", 5)]),
    (
        "hopp over",
        [
            (1, "B", "x", 1, "failed", 10),
            (2, "B", "x", 2, "skipped", 9),
            (3, "B", "x", 3, "ok", 2),
        ],
    ),
    (
        "avsluttende hopp",
        [
            (1, "B", "x", 1, "failed", 9),
            (2, "B", "x", 2, "ok", 6),
            (3, "B", "x", 3, "skipped", 3),
        ],
    ),
    (
        "overstyr feil",
        [
            (3, "C", "x", 1, "failed", 5),
            (7, "C", "x", 1, "skipped", 9),
            (1, "C", "x", 2, "ok", 6),
        ],
    ),
    (
        "overstyr seier",
        [
            (1, "C", "x", 1, "failed", 5),
            (4, "C", "x", 2, "ok", 2),
            (7, "C", "x", 2, "failed", 9),
            (2, "C", "x", 6, "ok", 1),
        ],
    ),
    (
        "like beløp",
        [
            (1, "A", "z", 1, "failed", 4),
            (2, "A", "z", 2, "failed", 4),
            (3, "A", "z", 3, "ok", 4),
            (4, "A", "w", 1, "failed", 4),
            (5, "A", "w", 2, "ok", 4),
        ],
    ),
    (
        "avgrensning",
        [
            (1, "A", "x", 1, "failed", 7),
            (2, "B", "x", 2, "ok", 4),
            (3, "A", "y", 4, "ok", 2),
            (4, "D", "x", 2, "ok", 4),
        ],
    ),
    (
        "blandet historikk",
        [
            (
                i + 1,
                "ABC"[i % 3],
                "wxyz"[(i // 3) % 4],
                1 + ((i // 12) * 5) % 7,
                ("ok", "failed", "skipped", "failed", "ok")[(i + i // 12) % 5],
                i % 11,
            )
            for i in range(93)
        ],
    ),
)


def recovered(rows):
    winners = {}
    for rid, project, task, attempt, state, tokens in rows:
        history = winners.setdefault((project, task), {})
        history[attempt] = max(history.get(attempt, ()), (rid, state, tokens))
    out = []
    for project, n, total in expected(rows):
        count = waste = 0
        for (owner, _), history in winners.items():
            if owner != project or history[max(history)][1] != "ok":
                continue
            failed = []
            for attempt in sorted(history, reverse=True)[1:]:
                _, state, tokens = history[attempt]
                if state == "ok":
                    break
                if state == "failed":
                    failed.append(tokens)
            count += bool(failed)
            waste += sum(failed)
        out.append((project, n, total, count, waste))
    return out


def authorize(action, table, column, database, source):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and table in ("runs", "projects"):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and column in {
        "sum",
        "count",
        "coalesce",
        "ifnull",
        "max",
        "min",
        "row_number",
        "rank",
        "dense_rank",
        "iif",
        "total",
        "first_value",
        "last_value",
        "nullif",
        "abs",
        "printf",
        "format",
    }:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def check(sql, rows, extension=False):
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
        CREATE TABLE projects(id TEXT NOT NULL PRIMARY KEY);
        INSERT INTO projects VALUES('C'),('A'),('B');
        CREATE TABLE runs(id INTEGER PRIMARY KEY,project TEXT NOT NULL,task TEXT NOT NULL,
            attempt INTEGER NOT NULL,state TEXT NOT NULL,tokens INTEGER NOT NULL);
        PRAGMA temp_store=MEMORY;
        """)
        db.executemany("INSERT INTO runs VALUES(?,?,?,?,?,?)", rows)
        db.execute("PRAGMA query_only=ON")
        for which, limit in [
            (sqlite3.SQLITE_LIMIT_LENGTH, 16384),
            (sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 50),
            (sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 10),
            (sqlite3.SQLITE_LIMIT_VDBE_OP, 8000),
            (sqlite3.SQLITE_LIMIT_ATTACHED, 0),
        ]:
            db.setlimit(which, limit)

        def guard(action, table, column, database, source):
            if (
                extension
                and action == sqlite3.SQLITE_FUNCTION
                and column in ("lag", "lead")
            ):
                return sqlite3.SQLITE_OK
            return authorize(action, table, column, database, source)

        db.set_authorizer(guard)
        db.set_progress_handler(lambda: 1, 100000)
        cursor = db.execute(sql)
        result = cursor.fetchmany(4)
        if extension:
            return (
                [c[0] for c in cursor.description]
                == ["id", "tasks", "tokens", "recovered", "waste"]
                and all(type(x) is int for row in result for x in row[1:])
                and result == recovered(rows)
            )
        return result == expected(rows)


def evaluate(sql, extension=False):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 3500:
        return []
    passed = []
    for name, rows in RECOVERY if extension else FIXTURES:
        try:
            if check(sql, rows, extension):
                passed.append(name)
        except (sqlite3.Error, ValueError, OverflowError, MemoryError):
            continue
    return passed


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (128 << 20, 128 << 20))
    print(json.dumps(evaluate(json.load(sys.stdin), sys.argv[1:] == ["recovery"])))
