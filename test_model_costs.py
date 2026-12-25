import csv
import io
import json
import sqlite3
import unittest
from contextlib import closing
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import dispatch
import model_costs
import model_management as models
from benchmarks import library, report, view
from runner import suites
from runner.model_runtime import MODELS

STAMP = "2026-12-25 14:44:00"


def metrics(model):
    return {
        "version": MODELS[model][1],
        "input": 1000,
        "cached": 700,
        "cache_write": 100,
        "output": 200,
        "reasoning": 140,
        "elapsed_ms": 50,
    }


def sample(case, model, trial, score):
    return {
        "id": trial,
        "series": "p1-v1-test",
        "exercise": case,
        "trial": trial,
        "model": model,
        "effort": "low",
        "state": "ferdig",
        "started": STAMP,
        "metrics": metrics(model) | {"prompt": suites.digest(case)},
        "verdict": {"score": score},
        "result": "{}",
    }


class CostTests(unittest.TestCase):
    def test_normalization_and_breakdown(self):
        for name, expected in (
            ("opus", "0.00574"),
            ("fable", "0.01134"),
            ("astra", "0.01088"),
        ):
            m = metrics(name) | {"cost": 999}
            q = model_costs.estimate(m, STAMP)
            self.assertEqual(q.usd, Decimal(expected))
            self.assertEqual(q.export()["total_usd"], float(expected))
            self.assertEqual(m["cost"], 999)
        # Runner's input includes both reads and writes. Reasoning is part of output.
        self.assertEqual(q.ordinary, Decimal("0.0016"))
        self.assertEqual(q.cached, Decimal("0.00028"))
        self.assertEqual(q.write, Decimal("0.001"))
        self.assertEqual(q.output, Decimal("0.008"))

    def test_astra_long_context_and_fast(self):
        m = metrics("astra") | {"input": 272000}
        self.assertEqual(model_costs.estimate(m, STAMP).ordinary, Decimal("2.1696"))
        m["input"] += 1
        q = model_costs.estimate(m, STAMP, True)
        self.assertEqual(q.ordinary, Decimal("8.678432"))
        self.assertEqual(q.output, Decimal("0.024"))
        self.assertEqual(q.usd, 2 * model_costs.estimate(m, STAMP).usd)
        self.assertIsNone(model_costs.estimate(metrics("opus"), STAMP, True))

    def test_history_and_unknowns(self):
        m = metrics("opus")
        future = date(2027, 1, 1)
        with patch.dict(
            model_costs.CARDS,
            {
                future: {
                    m["version"]: model_costs.Rates(4, Decimal(".20"), 8, 30, "1 t")
                }
            },
        ):
            self.assertEqual(
                model_costs.estimate(m, "2027-01-01").usd, Decimal("0.00774")
            )
            self.assertEqual(model_costs.estimate(m, STAMP).usd, Decimal("0.00574"))
        for when in [None, "2026-12-24", "invalid"]:
            self.assertIsNone(model_costs.estimate(m, when))
        for invalid in [
            {"version": "other"},
            {"cached": None},
            {"input": -1},
            {"cache_write": True},
            {"output": 1.5},
            {"cache_write": 301},
        ]:
            self.assertIsNone(model_costs.estimate(m | invalid, STAMP))
        self.assertIsNone(model_costs.estimate({"cost": 1.5}, STAMP))

    def test_all_attempts_and_zero_success(self):
        rows = [
            sample(
                "ports", m, t, 100 if m == "opus" or (m == "astra" and t == 1) else 0
            )
            for m in MODELS
            for t in (1, 2, 3)
        ]
        rows[0]["metrics"]["cost"] = 3
        rows[-1]["metrics"]["output"] = 300
        data = report.build(rows)
        table = {g["model"]: g for g in data["summary"]}
        self.assertEqual(table["opus"]["per_job_usd"], table["opus"]["per_success_usd"])
        self.assertEqual(table["astra"]["per_success_usd"], 0.03664)
        self.assertAlmostEqual(table["astra"]["per_job_usd"], 0.03664 / 3)
        self.assertIsNone(table["fable"]["per_success_usd"])
        self.assertEqual(table["fable"]["per_job_usd"], 0.01134)
        self.assertEqual(data["by_exercise"]["ports"], data["summary"])
        self.assertNotIn("pricing", rows[0])
        self.assertEqual(data["rows"][0]["metrics"]["cost"], 3)
        self.assertIn("USD/vellykket", view.card(rows))
        self.assertIn("0,03664", view.card(rows))
        stream = io.StringIO()
        report.summary_csv(data, stream)
        csv_rows = {
            r[0]: r
            for r in list(csv.reader(io.StringIO(stream.getvalue()), delimiter=";"))[1:]
        }
        self.assertEqual(csv_rows["fable"][-1], "")
        self.assertEqual(csv_rows["astra"][-1], "0,036640000")

    def test_missing_rate_preserves_scores_and_excludes_unmatched_costs(self):
        rows = [
            sample(k, m, t, 100)
            for m in MODELS
            for t in (1, 2, 3)
            for k in ("routing", "ports")
        ]
        rows[0]["metrics"].pop("cached")
        rows[1]["state"] = "feilet"
        table = {g["model"]: g for g in library.summarize(rows)}
        self.assertEqual(table["opus"]["n"], 3)
        self.assertEqual(table["opus"]["priced"], 2)
        self.assertEqual(table["opus"]["score"], 100)
        for field in ("cost_usd", "per_job_usd", "per_success_usd"):
            self.assertIsNone(table["opus"][field])
        self.assertEqual(table["astra"]["cost_usd"], 0.03264)

    def test_cf_v1_export_and_mixed_levels(self):
        rows = []
        for level in suites.EFFORTS:
            for model in MODELS:
                r = sample("query", model, 1, 100)
                r.update(series="cf-v1-test", effort=level)
                r.pop("trial")
                if level == "medium":
                    r["metrics"]["output"] += 100
                rows.append(r)
        result = report.build(rows)
        self.assertEqual(len(result["summary"]), 9)
        self.assertTrue(all(r["trial"] == 1 for r in result["rows"]))
        self.assertEqual(
            [r["cost_usd"] for r in result["summary"] if r["model"] == "opus"],
            [0.00574, 0.00774, 0.00574],
        )

    def test_model_panel_and_sql_totals(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.row_factory = sqlite3.Row
            dispatch.init(db)
            for fast in [0, 1]:
                db.execute(
                    "INSERT INTO codex_jobs(project,mode,started,metrics,fast) VALUES('example','qa',?,?,?)",
                    (STAMP, json.dumps(metrics("astra")), fast),
                )
            row = models.summary(db)[0]
            self.assertEqual(row["estimated_usd"], 0.03264)
            self.assertEqual(row["estimates"], 0)
            self.assertIn("0,01632", models.panel(db, "fake", "", ""))
            db.execute(
                "UPDATE codex_jobs SET metrics=json_remove(metrics,'$.cached') WHERE fast=1"
            )
            row = models.summary(db)[0]
            self.assertIsNone(row["estimated_usd"])
            self.assertEqual(row["priced"], 1)
