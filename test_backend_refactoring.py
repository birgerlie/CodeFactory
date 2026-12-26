"""Run against one isolated Code Factory source tree. Only temporary local data."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import dispatch
import factory
import model_costs
import model_management as m
from benchmarks import library
from test_models import CLAUDE, CODEX, PROJECT


class Classification(unittest.TestCase):
    def test_risk_and_rename(self):
        f = "Refaktorer betaling med navneendring"
        self.assertEqual(
            m.profile("backend", f), ("opus", "high", "Oppgaven berører risiko")
        )
        t = m.task_for("backend", f)
        self.assertEqual((t.risk, t.case, t.floor), (True, "routing", "high"))

    def test_scans(self):
        with (
            patch.object(m, "RISK", wraps=m.RISK) as risk,
            patch.object(m, "SIMPLE", wraps=m.SIMPLE) as simple,
        ):
            t = m.task_for("backend", "Refaktorer en funksjon")
            self.assertEqual((risk.search.call_count, simple.search.call_count), (1, 1))
            self.assertEqual(t.case, "routing")


class Queue(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(factory, "HOME", Path(tmp)))
        dispatch.claim(provider="claude", catalog=CLAUDE)
        dispatch.claim(catalog=CODEX)

    def send(self, key="compare", project=PROJECT, role="backend"):
        return dispatch.request(project, role, "Eksempel", f"model/{key}/medium")

    def rows(self):
        with factory.database() as db:
            return [
                tuple(r)
                for r in db.execute(
                    "SELECT id,batch,model,state FROM codex_jobs ORDER BY id"
                )
            ]

    def test_repeat_and_overlap(self):
        self.assertEqual(self.send("review"), 2)
        original = self.rows()
        self.assertTrue(original[0][1] and original[0][1] == original[1][1])
        self.assertEqual(self.send("review"), 0)
        self.assertEqual(self.send("compare"), 0)
        self.assertEqual(original, self.rows())
        with factory.database() as db:
            db.execute("UPDATE codex_jobs SET state='ferdig'")
        self.assertEqual(self.send("review"), 2)
        self.assertEqual(len(self.rows()), 4)

    def test_single_late_conflict(self):
        self.assertEqual(self.send("astra"), 1)
        job = dispatch.claim(catalog=CODEX)
        self.assertEqual(job["model"], "astra")
        self.assertEqual(self.send(), 0)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.send(role="qa"), 3)
        self.assertEqual(self.send(project="birgerlie/CNE"), 3)

    def test_ignore_benchmark(self):
        self.assertEqual(self.send("opus"), 1)
        with factory.database() as db:
            db.execute("UPDATE codex_jobs SET series='test'")
        self.assertEqual(self.send(), 3)

    def test_two_clients(self):
        meet = Barrier(2)

        def send(_):
            meet.wait(timeout=10)
            return self.send()

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(send, range(2))), [0, 3])
        rows = self.rows()
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r[1] for r in rows}), 1)

    def test_queries(self):
        with factory.database() as db:
            dispatch.init(db)
            log = []
            db.set_trace_callback(log.append)
            self.assertEqual(
                m.submit(db, PROJECT, "backend", "Eksempel", "model/compare/medium"), 3
            )
            selects = [sql for sql in log if "SELECT 1 FROM codex_jobs" in sql]
            self.assertEqual(len(selects), 1)


class Pricing(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "started": "2026-12-25 12:00:00",
                "metrics": {
                    "version": "claude-opus-5-6",
                    "input": n,
                    "cached": 0,
                    "cache_write": 0,
                    "output": 0,
                },
            }
            for n in (5000, 10000)
        ]

    def test_known_and_zero(self):
        for successes, price in [(1, 0.06), (0, None)]:
            self.assertEqual(
                library.costs(self.rows, successes),
                {
                    "priced": 2,
                    "cost_usd": 0.06,
                    "per_job_usd": 0.03,
                    "per_success_usd": price,
                },
            )

    def test_missing(self):
        del self.rows[1]["metrics"]["cached"]
        result = library.costs(self.rows, 1)
        self.assertEqual(result, model_costs.summarize(self.rows, 1))
        self.assertEqual(
            result,
            {
                "priced": 1,
                "cost_usd": None,
                "per_job_usd": None,
                "per_success_usd": None,
            },
        )

    def test_keyword_compatibility(self):
        self.assertEqual(
            library.costs(self.rows, perfect=1), library.costs(self.rows, 1)
        )
