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


def check(sql, rows):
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
        db.set_authorizer(authorize)
        db.set_progress_handler(lambda: 1, 100000)
        return db.execute(sql).fetchmany(4) == expected(rows)


def evaluate(sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 3500:
        return []
    passed = []
    for name, rows in FIXTURES:
        try:
            if check(sql, rows):
                passed.append(name)
        except (sqlite3.Error, ValueError, OverflowError, MemoryError):
            continue
    return passed


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (128 << 20, 128 << 20))
    print(json.dumps(evaluate(json.load(sys.stdin))))
