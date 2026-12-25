import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dispatch
import factory
from benchmarks import grading, library
from runner import suite_v1 as suite
from runner import suites, worker
from runner.model_runtime import MODELS

ANSWERS = {
    "query": {
        "sql": """WITH r AS (SELECT *,row_number() OVER
        (PARTITION BY project,task ORDER BY attempt DESC,id DESC) n FROM runs)
        SELECT p.id,count(r.id),coalesce(sum(tokens),0) FROM projects p
        LEFT JOIN r ON r.project=p.id AND r.n=1 AND state='ok'
        GROUP BY p.id ORDER BY p.id"""
    },
    "qa": {
        "tests": [
            [400, 90, 0, 59],
            [100, 0, 0, 100],
            [10, 0, 0, 29],
            [10, 0, 1, 15],
            [45, 10, 1, 41],
            [51, 5, 1, 48],
        ]
    },
    "graph": {
        "remove": ["CA", "DA", "DE", "GE", "CF", "BE"],
        "cost": 17,
        "order": "EFGABHCD",
    },
    "review": {"bugs": list("BDFGI"), "witness": [["a", "x"], ["b", "z"], ["a", ""]]},
    "replay": {
        "claims": list("ABCDEABFCDGF-C-D"),
        "acks": [0, 0, 1, 0, 1, 0, 1, 0, 0, 0],
        "waiting": [],
    },
}


class GradingTests(unittest.TestCase):
    def test_frozen_prompts_and_keys(self):
        self.assertEqual(
            suite.signature(),
            "dea3a945e032b9aaccc2e3bfd1a28e10d74f2a9729d85b5363b46798179da9b6",
        )
        self.assertEqual(ANSWERS.keys(), suite.CASES.keys())
        for case, answer in ANSWERS.items():
            with self.subTest(case=case):
                self.assertEqual(
                    grading.grade(case, json.dumps(answer)),
                    {"score": 100, "missed": []},
                )
                for bad in ["{", "{}", "[]", "not JSON"]:
                    self.assertEqual(grading.grade(case, bad)["score"], 0)

    def test_sql_read_only(self):
        for sql in [
            "DELETE FROM runs",
            "PRAGMA database_list",
            "SELECT * FROM sqlite_master",
            "ATTACH DATABASE ':memory:' AS other",
            "SELECT 1;SELECT 2",
        ]:
            self.assertFalse(any(grading.query({"sql": sql}).values()))
        wrong = ANSWERS["query"]["sql"].replace("attempt DESC,", "")
        self.assertFalse(grading.query({"sql": wrong})["forsøk foran id"])

    def test_graph_optimum(self):
        def cost(order):
            positions = {name: i for i, name in enumerate(order)}
            return sum(
                c for (a, b), c in grading.EDGES.items() if positions[a] > positions[b]
            )

        self.assertEqual(
            min(
                cost(order)
                for order in itertools.permutations("ABCDEFGH")
                if order.index("A") < order.index("B")
                and order.index("E") < order.index("F")
            ),
            17,
        )

    def test_bad_certificates_and_invalid_vectors(self):
        self.assertEqual(
            grading.grade(
                "graph", json.dumps(ANSWERS["graph"] | {"order": "ABCDEFGH"})
            )["score"],
            0,
        )
        self.assertFalse(
            any(grading.qa({"tests": [[True, 0, 0, 20], [10, 0, 0, 0]]}).values())
        )
        self.assertLess(
            grading.grade("review", json.dumps(ANSWERS["review"] | {"witness": []}))[
                "score"
            ],
            100,
        )
        self.assertLess(
            grading.grade("replay", json.dumps(ANSWERS["replay"] | {"acks": []}))[
                "score"
            ],
            100,
        )


class SeriesTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(factory, "HOME", Path(root)))
        self.project = library.PROJECT
        for provider in ["codex", "claude"]:
            self.assertFalse(self.pull(provider))

    def pull(self, provider, signature=None):
        return dispatch.claim(
            provider=provider,
            suite=signature or suites.signature(),
            catalog={
                k: list(suite.EFFORTS) for k, v in MODELS.items() if v[0] == provider
            },
        )

    def start(self, choice):
        return dispatch.request(self.project, "qa", preference="bench/cf-v1/" + choice)

    def test_limits_isolation_and_priority(self):
        self.assertEqual(self.start("all"), 45)
        self.assertEqual(self.start("all"), 0)
        self.assertFalse(self.pull("codex", "old"))
        self.assertTrue(dispatch.request(self.project, "qa"))
        self.assertFalse(self.pull("codex")["exercise"])
        job = self.pull("claude")
        self.assertEqual(self.start("stop"), 44)
        self.assertFalse(self.pull("codex"))
        self.assertTrue(job["exercise"])
        self.assertIn("Stopp ventende", dispatch.panel("test"))

    def test_scorecards(self):
        self.assertEqual(self.start("high"), 15)
        for provider in ["claude", "codex"]:
            while job := self.pull(provider):
                case = job["exercise"]
                job["context"] = {"earlier": "should never be included"}
                self.assertEqual(worker.build_prompt(job), suite.prompt(case))
                answer = json.dumps(ANSWERS[case])
                dispatch.finish(
                    job["id"],
                    job["ticket"],
                    answer,
                    True,
                    "Claude" if provider == "claude" else "ChatGPT",
                    provider,
                    {
                        "version": MODELS[job["model"]][1],
                        "prompt": suite.digest(case),
                        "input": 12,
                        "output": 4,
                        "cached": 8,
                        "elapsed_ms": 1500,
                    },
                )
        with factory.database() as db:
            rows = library.results(
                db, db.execute("SELECT series FROM codex_jobs LIMIT 1").fetchone()[0]
            )
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 0)
        self.assertEqual(len(library.summarize(rows)), 3)
        self.assertTrue(
            all(
                r["score"] == 100 and r["tokens"] == 80 for r in library.summarize(rows)
            )
        )
        rows[1]["metrics"]["prompt"] = "not the prompt"
        self.assertTrue(all(r["n"] == 4 for r in library.summarize(rows)))
        self.assertIn("5/5 sammenlignbare", dispatch.panel("test"))

    def test_stale_worker_and_wrong_prompt(self):
        self.pull("claude", "old")
        with self.assertRaises(ValueError):
            self.start("medium")
        self.assertIn("error", library.assess("graph", "{}", {"prompt": "wrong"}))
