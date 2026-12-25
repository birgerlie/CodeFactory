"""Synthetic project outcomes. Never contact a model or write to an owner database."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import dispatch
import factory
import model_costs
import model_learning as learning
import model_management as management
import model_selection as selection
from runner.model_runtime import MODELS
from test_model_selection import CATALOG, seed
from test_models import CLAUDE, CODEX, PROJECT

OTHER = "birgerlie/CNE"


def example(
    db,
    i,
    rating,
    model="astra",
    level="low",
    *,
    role="backend",
    project=PROJECT,
    focus="Refaktorer kø",
    ms=1000,
    output=100,
):
    provider, version = MODELS[model]
    metrics = {
        "version": version,
        "source": "cli" if model == "astra" else "reported",
        "prompt": f"{i:064x}",
        "elapsed_ms": ms,
        "input": 100,
        "cached": 0,
        "cache_write": 0,
        "output": output,
    }
    return db.execute(
        """INSERT INTO codex_jobs
        (project,mode,focus,model,effort,provider,used,metrics,started,state,result,rating,reason)
        VALUES (?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,'ferdig','<private>give me 5</private>',?,'manual')""",
        (
            project,
            role,
            f"{focus} {i}",
            model,
            level,
            provider,
            "Claude" if provider == "claude" else "ChatGPT",
            json.dumps(metrics),
            rating,
        ),
    ).lastrowid


def pick(
    db, focus="Refaktorer kontroll", project=PROJECT, role="backend", catalog=CATALOG
):
    return management.automatic_choice(db, role, focus, catalog, project=project)


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.object(
                factory, "HOME", Path(self.enterContext(tempfile.TemporaryDirectory()))
            )
        )
        # Exercise the sliding SQLite window on any CI day with a known price card.
        self.enterContext(
            patch.dict(
                model_costs.CARDS, {date.min: model_costs.CARDS[date(2026, 12, 25)]}
            )
        )
        dispatch.claim(provider="claude", catalog=CLAUDE)
        dispatch.claim(catalog=CODEX)

    def test_preview_and_queue_apply_the_same_local_choice(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 5)
            d = pick(db)
            self.assertTrue(d.learned)
            self.assertEqual((d.model, d.level), ("astra", "low"))
            self.assertIn("Utgangspunkt Opus medium", d.reason)
        focus = "Refaktorer <secret>"
        self.assertEqual(
            dispatch.request(PROJECT, "backend", focus, selection.PREVIEW), 0
        )
        with factory.database() as db:
            snapshot = db.execute("SELECT data FROM model_preview").fetchone()[0]
            self.assertNotIn("<secret>", snapshot)
            self.assertNotIn("private", snapshot)
            html = management.last_preview(db)
            self.assertIn("Astra · low", html)
            self.assertIn("3/3 nyttige", html)
            self.assertIn("USD/nyttig", html)
            self.assertEqual(
                db.execute("SELECT count(*) FROM codex_jobs").fetchone()[0], 3
            )
        self.assertEqual(
            dispatch.request(PROJECT, "backend", focus, selection.ROUTE), 1
        )
        job = dispatch.claim(catalog=CODEX)
        self.assertEqual((job["model"], job["effort"]), ("astra", "low"))
        self.assertNotIn("history", job)
        self.assertNotIn("reason", job)
        # A correction affects the next decision, never a job already claimed.
        dispatch.request(PROJECT, "backend", "", "rate/1/clear")
        with factory.database() as db:
            self.assertEqual(pick(db).model, "opus")
            stored = db.execute(
                "SELECT reason FROM codex_jobs WHERE id=?", (job["id"],)
            ).fetchone()[0]
            self.assertEqual(stored, d.reason)
        metrics = {
            "version": MODELS["astra"][1],
            "source": "cli",
            "prompt": "a" * 64,
            "elapsed_ms": 900,
            "input": 50,
            "output": 75,
            "cached": 0,
            "cache_write": 0,
            "rating": 5,
        }
        dispatch.finish(
            job["id"], job["ticket"], "Rating: 5", True, "ChatGPT", "codex", metrics
        )
        with factory.database() as db:
            self.assertFalse(pick(db).learned)
        dispatch.request(PROJECT, "backend", "", f"rate/{job['id']}/5")
        with factory.database() as db:
            self.assertTrue(pick(db).learned)

    def test_preview_compatible_across_upgrade_and_rollback(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 5)
            management.save_preview(db, PROJECT, [pick(db, role="qa"), pick(db)])
            payload = json.loads(
                db.execute("SELECT data FROM model_preview").fetchone()[0]
            )
            for item in payload["choices"]:
                self.assertEqual(set(item), {"model", "level", "reason", "ranking"})
            self.assertEqual(payload["choices"][1]["ranking"], [])
            self.assertIn("USD/nyttig", management.last_preview(db))
            del payload["experience"]
            db.execute("UPDATE model_preview SET data=?", (json.dumps(payload),))
            self.assertIn("Astra · low", management.last_preview(db))

    def test_scope_and_eligibility(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 5)
                example(db, i, 5, "fable", "high", project=OTHER)
            self.assertEqual(pick(db, project=OTHER).model, "fable")
            self.assertEqual(pick(db).model, "astra")
            self.assertFalse(pick(db, role="frontend").history)
            for focus in ("SQL", "Refaktorer betaling", "rett stavefeil", "Vurder"):
                self.assertFalse(pick(db, focus).history)
            self.assertFalse(pick(db, catalog=CLAUDE).history)
            self.assertEqual(pick(db, "Refaktorer betaling").level, "high")
            for expr in [
                "project='x'",
                "mode='frontend'",
                "effort='max'",
                "fast=1",
                "rating=NULL",
                "rating=6",
                "rating=2.5",
                "state='feilet'",
                "started=datetime('now','-91 days')",
                "started=NULL",
                "batch='compare'",
                "series='p1-v1'",
                "exercise='routing'",
                "discussion='other'",
                "provider='claude'",
                "used='API-reserve'",
                "preference='api'",
                "metrics=NULL",
                "metrics='[]'",
                "metrics='broken'",
                "metrics=json_set(metrics,'$.version','old')",
                "metrics=json_set(metrics,'$.source','unknown')",
                "metrics=json_remove(metrics,'$.prompt')",
            ]:
                with self.subTest(expr):
                    db.execute("SAVEPOINT skip")
                    db.execute(
                        f"UPDATE codex_jobs SET {expr} WHERE project=?", (PROJECT,)
                    )
                    self.assertFalse(pick(db).history)
                    db.execute("ROLLBACK TO skip")
                    db.execute("RELEASE skip")

    def test_vote_requires_owner_job_identity_and_can_be_changed_or_cleared(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 5 if i else None)
            example(db, 8, None)
            db.execute("UPDATE codex_jobs SET series='test' WHERE id=4")
        for project, role, id_ in [
            (OTHER, "backend", 1),
            (PROJECT, "qa", 1),
            (PROJECT, "backend", 4),
        ]:
            self.assertFalse(dispatch.request(project, role, "", f"rate/{id_}/5"))
        for route in ("rate/1/0", "rate/1/6", "rate/1/-1", "rate/x/clear"):
            with self.assertRaises(ValueError):
                dispatch.request(PROJECT, "backend", "", route)
        for score, n, learned in [
            ("5", 3, True),
            ("5", 3, True),
            ("1", 3, False),
            ("clear", 2, False),
        ]:
            dispatch.request(PROJECT, "backend", "Refaktorer", selection.PREVIEW)
            self.assertTrue(dispatch.request(PROJECT, "backend", "", f"rate/1/{score}"))
            with factory.database() as db:
                self.assertFalse(management.last_preview(db))
                d = pick(db)
                self.assertEqual(d.learned, learned)
                self.assertEqual(d.history[0].n, n)
                self.assertEqual(
                    db.execute("SELECT count(*) FROM codex_jobs").fetchone()[0], 4
                )

    def test_duplicate_input_and_recent_window(self):
        with factory.database() as db:
            for score in (5, 5, 1):
                example(db, 1, score)
            example(db, 2, 2)
            db.execute("UPDATE codex_jobs SET focus='  REFAKTORER kø  1 ' WHERE id=4")
            self.assertEqual(pick(db).history[0].n, 1)
            self.assertEqual(pick(db).history[0].average, 2)
            for i in range(3, 3 + learning.MAX_PER_PAIR):
                example(db, i, 5)
            d = pick(db)
            self.assertEqual(
                (d.history[0].n, d.history[0].average), (learning.MAX_PER_PAIR, 5)
            )

    def test_cost_per_useful_includes_poor_answers_missing_cost_is_never_free(self):
        with factory.database() as db:
            for i, rating in enumerate([5, 5, 2]):
                example(db, i, rating, ms=1000 * (i + 1))
            x = pick(db).history[0]
            self.assertEqual((x.average, x.useful, x.seconds), (4, 2, 2))
            self.assertAlmostEqual(
                x.per_success, 3 * (100 * 8 + 100 * 40) / 1000000 / 2
            )
            db.execute(
                "UPDATE codex_jobs SET metrics=json_remove(metrics,'$.cached') WHERE id=3"
            )
            d = pick(db)
            self.assertFalse(d.learned)
            self.assertIsNone(d.history[0].per_success)
            db.execute(
                "UPDATE codex_jobs SET metrics=json_set(metrics,'$.cached',0,'$.elapsed_ms',0) WHERE id=1"
            )
            self.assertIsNone(pick(db).history[0].seconds)

    def test_weak_choices_fall_back_without_bypassing_floor_or_manual_choice(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 2, "opus", "high", focus="Refaktorer betaling")
            d = pick(db, "Refaktorer betaling")
            self.assertNotEqual(d.model, "opus")
            self.assertEqual(d.level, "high")
            self.assertIn("Lav nytte", d.reason)
            only = pick(
                db, "Refaktorer betaling", catalog={"opus": ["high", "low", "max"]}
            )
            self.assertIn("Vurder manuelt", only.reason)
            self.assertEqual((only.model, only.level), ("opus", "high"))
            with self.assertRaises(selection.Unavailable):
                pick(db, "Refaktorer betaling", catalog={"opus": ["low", "max"]})
        dispatch.request(PROJECT, "backend", "Refaktorer betaling", "model/opus/high")
        self.assertEqual(
            dispatch.claim(provider="claude", catalog=CLAUDE)["model"], "opus"
        )

    def test_benchmark_needs_local_evidence_on_winner_and_keeps_quality_gate(self):
        with factory.database() as db:
            seed(db)
            for i in range(3):
                example(db, i, 5, "opus", "medium")
            d = pick(db)
            self.assertFalse(d.learned)
            self.assertEqual(d.model, "astra")
            for i in range(3):
                example(db, i, 4)
            local = pick(db)
            self.assertTrue(local.learned)
            self.assertEqual((local.model, local.level), ("opus", "medium"))
            db.execute("""UPDATE codex_jobs SET verdict='{"score":85}'
                WHERE exercise='routing' AND model='opus' AND effort='medium'""")
            self.assertEqual(pick(db).model, "astra")
            self.assertEqual(len(pick(db).history), 1)
            self.assertTrue(all(c.n == 3 for c in selection.evidence(db, "routing")))

    def test_no_local_promotion_when_all_measured_options_failed(self):
        with factory.database() as db:
            seed(db)
            db.execute("""UPDATE codex_jobs SET verdict='{"score":80}'
                WHERE exercise='routing'""")
            for i in range(3):
                example(db, i, 5)
            d = pick(db)
            self.assertEqual((d.model, d.level), ("opus", "medium"))
            self.assertFalse(d.learned)
            self.assertIn("satt på vent", d.reason)

    def test_role_tasks_and_simple_changes_learn_separately(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 5, focus="Vurder skjerm", role="design")
            d = pick(db, "Foreslå layout", role="design")
            self.assertEqual((d.model, d.level), ("astra", "low"))
            self.assertFalse(pick(db, "Rett stavefeil", role="design").history)
            self.assertFalse(pick(db, "Ny layout", role="design", project=None).history)

    def test_local_speed_and_cost_only_compete_within_quality_gap(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 5, "fable", "high", ms=2000, output=500)
                example(db, i, 5, "fable", "medium", ms=500, output=10)
                example(db, i, 4, "astra", "low", ms=1, output=1)
            d = pick(db)
            self.assertEqual((d.model, d.level), ("fable", "medium"))
            self.assertEqual(len(d.ranking), 2)
            db.execute("UPDATE codex_jobs SET rating=3 WHERE effort='medium' AND id=2")
            self.assertEqual(pick(db).level, "high")

    def test_team_applies_role_specific_feedback_and_continues_collecting(self):
        with factory.database() as db:
            for i in range(3):
                example(db, i, 5, "fable", "low", project=OTHER)
                example(db, i, 5, "opus", "high", project=OTHER, role="qa")
        dispatch.request(OTHER, "team", "Refaktorer", selection.ROUTE)
        with factory.database() as db:
            jobs = {
                r["mode"]: (r["model"], r["effort"])
                for r in db.execute(
                    "SELECT mode,model,effort FROM codex_jobs WHERE state='venter'"
                )
            }
            self.assertEqual(jobs["backend"], ("fable", "low"))
            self.assertEqual(jobs["qa"], ("opus", "high"))
            self.assertEqual(jobs["security"], ("opus", "high"))
