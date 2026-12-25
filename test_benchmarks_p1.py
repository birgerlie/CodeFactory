"""Reference implementations and regression cases for P1-v1. Never sent to workers."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dispatch
import factory
from benchmarks import grading, library, p1, view
from runner import suite_p1, suite_v1, suites, worker
from runner.model_runtime import MODELS

SQL = """WITH raw AS (
    SELECT *,row_number() OVER(PARTITION BY project,task,attempt ORDER BY id DESC) AS v FROM runs
), history AS (
    SELECT *,row_number() OVER(PARTITION BY project,task ORDER BY attempt DESC) AS rn,
    sum(state='ok') OVER(PARTITION BY project,task ORDER BY attempt DESC) AS wins
    FROM raw WHERE v=1
), task_stats AS (
    SELECT project,task,sum(CASE WHEN rn=1 THEN tokens ELSE 0 END) AS tokens,
    max(state='failed' AND wins=1) AS recovered,
    sum(CASE WHEN state='failed' AND wins=1 THEN tokens ELSE 0 END) AS waste
    FROM history GROUP BY project,task HAVING max(rn=1 AND state='ok')
)
SELECT p.id,count(task) AS tasks, coalesce(sum(tokens),0) AS tokens,
coalesce(sum(recovered),0) AS recovered,coalesce(sum(waste),0) AS waste
FROM projects p LEFT JOIN task_stats t ON p.id=t.project GROUP BY p.id ORDER BY p.id"""
RULES = [
    s.split()
    for s in (
        "10-1--1- audit",
        "1------- drop",
        "-100-1-1 ship",
        "--0--1-- wait",
        "-1-1--0- audit",
        "---1--0- drop",
        "--01---- retry",
        "---10--- retry",
        "-10-0--0 wait",
        "-1------ ship",
        "--1----0 audit",
        "----0-1- retry",
        "-------- wait",
    )
]
TESTS = [
    "00100111",
    "01011111",
    "00111101",
    "01011011",
    "00111110",
    "01110111",
    "01000010",
    "01111111",
    "01001111",
    "01111101",
    "11111111",
    "10111111",
]
DESIGN = {
    "bindings": {
        "purge": "Hl",
        "browse": "K",
        "resend": "Rfp",
        "ingest": "Lp",
        "archive": "HN",
        "replay": "RO",
        "rebuild": "NQ",
        "edit": "Lf",
        "sync": "LO",
    },
    "cost": 49,
    "modules": ["app.ports", "app.services", "infra.store", "bootstrap"],
    "adapter": ["DeltaStoreAdapter", "delta_store.py"],
    "contract": [0, "Unavailable", None, "", "Unavailable", False],
}
SOLUTIONS = {
    "recovery": {"sql": SQL},
    "routing": {"rules": RULES, "tests": TESTS},
    "ports": DESIGN,
}


class P1Tests(unittest.TestCase):
    def test_registry_and_solutions(self):
        self.assertEqual(
            suites.signature(),
            "9dea319034ee24f3b5d9e12dc5ea1602299233acc03d761273d0b9c278bcfc8c",
        )
        self.assertTrue(suite_p1.CASES.keys().isdisjoint(suite_v1.CASES))
        self.assertEqual(SOLUTIONS.keys(), suite_p1.CASES.keys())
        for case, solution in SOLUTIONS.items():
            with self.subTest(case=case):
                self.assertEqual(
                    grading.grade(case, json.dumps(solution)),
                    {"score": 100, "missed": []},
                )
                for bad in [
                    "[]",
                    "{}",
                    '{"rules":[["--------","wait"]]}',
                    "null",
                    '{"rules":[0]}',
                ]:
                    self.assertLess(grading.grade(case, bad)["score"], 100)

    def test_extension_breaking_compatibility(self):
        for invalid in [
            "DROP TABLE runs",
            SQL.replace("AS tasks", "AS total"),
            SQL.replace("ORDER BY p.id", "ORDER BY p.id DESC"),
        ]:
            self.assertEqual(
                grading.grade("recovery", json.dumps({"sql": invalid}))["score"], 0
            )
        self.assertFalse(
            grading.query({"sql": SQL.replace("wins=1", "wins>=1")}, True)[
                "forrige suksess"
            ]
        )
        self.assertFalse(
            grading.query({"sql": SQL.replace("id DESC", "id ASC")}, True)[
                "overstyr feil"
            ]
        )

    def test_deletion_detection_and_regression(self):
        self.assertEqual(len(p1.ORACLE), 256)
        self.assertEqual(p1.routing({"rules": RULES, "tests": []})["score"], 90)
        for index in range(len(RULES) - 1):
            reduced = RULES[:index] + RULES[index + 1 :]
            self.assertLess(p1.routing({"rules": reduced})["score"], 80)
        self.assertFalse(
            p1.ports(DESIGN | {"contract": [False, *DESIGN["contract"][1:]]})["get 1"]
        )
        self.assertFalse(
            p1.ports(DESIGN | {"bindings": DESIGN["bindings"] | {"browse": "Kg"}})[
                "browse"
            ]
        )

    def test_minimum_port_cost(self):
        # Exhaustive exact covers with an admissible bound on remaining injections.
        def partitions(left):
            if not left:
                yield set()
                return
            for port, (methods, _) in p1.PORTS.items():
                if min(left) in methods and set(methods) <= left:
                    for rest in partitions(left - set(methods)):
                        yield rest | {port}

        options = sorted(
            [list(partitions(set(need))) for need in p1.NEEDS.values()], key=len
        )
        lower = [
            sum(2 * min(map(len, choices)) for choices in options[i:])
            for i in range(len(options) + 1)
        ]
        best = 1000

        def search(i, used, value):
            nonlocal best
            if value + lower[i] >= best:
                return
            if i == len(options):
                best = value
                return
            for ports in sorted(options[i], key=len):
                extra = sum(p1.PORTS[k][1] for k in ports - used)
                search(i + 1, used | ports, value + extra + 2 * len(ports))

        search(0, set(), 0)
        self.assertEqual(best, 49)

    def test_matrix_and_matched_repetitions(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(factory, "HOME", Path(home)))
        with factory.database() as db:
            dispatch.init(db)
            for provider in ("claude", "codex"):
                library.heartbeat(db, provider, suites.signature())
            catalog = {k: list(suites.EFFORTS) for k in MODELS}

            def start(choice):
                return library.schedule(
                    db, library.PROJECT, "bench/p1-v1/" + choice, catalog
                )

            self.assertIn("81 kjøringer", view.panel(db, "fake", catalog))
            self.assertEqual(start("all"), 81)
            self.assertEqual(start("all"), 0)
            series = db.execute("SELECT series FROM codex_jobs LIMIT 1").fetchone()[0]
            rows = library.results(db, series)
            self.assertEqual(len({r["batch"] for r in rows}), 27)
            self.assertEqual(start("stop"), 81)
            self.assertEqual(start("medium"), 27)
        self.assertEqual(library.summarize(rows), [])
        for r in rows:
            case = r["exercise"]
            job = {
                "project": library.PROJECT,
                "mode": suites.CASES[case][1],
                "exercise": case,
                "context": {"secret": "never"},
            }
            self.assertEqual(worker.build_prompt(job), suites.prompt(case))
            r.update(
                state="ferdig",
                verdict={"score": 100},
                metrics={
                    "version": MODELS[r["model"]][1],
                    "input": 10,
                    "output": 5,
                    "cached": 3,
                    "elapsed_ms": 50,
                    "prompt": suites.digest(case),
                },
            )
        rows[0]["verdict"]["score"] = 40
        groups = library.summarize(rows)
        self.assertEqual(len(groups), 9)
        low = next(r for r in groups if r["score"] < 100)
        self.assertEqual(
            (
                low["score"],
                low["spread"],
                low["reliable"],
                low["tasks"],
                low["n"],
                low["tokens"],
            ),
            (93.33, 20, 2, 3, 9, 135),
        )
        self.assertIn("3/3 sammenlignbare", view.card(rows))
        rows[0]["trial"] = 2
        self.assertTrue(all(r["n"] == 6 for r in library.summarize(rows)))
        rows[0]["trial"] = 1
        rows[0]["metrics"].pop("output")
        self.assertTrue(all(r["n"] == 6 for r in library.summarize(rows)))
        rows[0]["series"] = "different"
        with self.assertRaises(ValueError):
            library.summarize(rows)
