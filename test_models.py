import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dispatch
import factory
import model_management as models
from runner import model_runtime as runtime

PROJECT = "birgerlie/CodeFactory"
CLAUDE = {
    "opus": ["low", "medium", "high", "max"],
    "fable": ["low", "medium", "high", "max"],
}
CODEX = {"astra": ["low", "medium", "high", "max", "fast"]}


class ModelTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(factory, "HOME", Path(root)))
        dispatch.claim(provider="claude", catalog=CLAUDE)
        dispatch.claim(catalog=CODEX)

    def submit(self, route, focus="Vurder kartet"):
        return dispatch.request(PROJECT, "backend", focus, "model/" + route)

    def test_role_task_override_and_fast(self):
        self.assertEqual(models.profile("security", "rename only")[1], "low")
        self.assertEqual(models.profile("security", "undersøk")[1], "high")
        self.assertEqual(models.profile("qa", "rename ved migrering")[1], "high")
        self.assertEqual(models.profile("product", "test")[0], "fable")
        self.assertTrue(self.submit("profile/auto", "Datamigrering"))
        self.assertFalse(dispatch.claim(provider="claude"))
        job = dispatch.claim(provider="claude", catalog=CLAUDE)
        self.assertEqual((job["model"], job["effort"]), ("opus", "high"))
        self.assertTrue(self.submit("astra-fast/max"))
        self.assertFalse(dispatch.claim(catalog={"astra": ["max"]}))
        self.assertFalse(dispatch.claim(catalog={"astra": ["medium", "fast"]}))
        job = dispatch.claim(catalog=CODEX)
        self.assertEqual(
            runtime.flags(job, "codex"),
            [
                "--model",
                "gpt-6.3-astra",
                "-c",
                'model_reasoning_effort="max"',
                "-c",
                'service_tier="fast"',
            ],
        )
        with self.assertRaises(ValueError):
            runtime.flags(job, "claude")

    def test_partial_catalog_and_atomic_dedup(self):
        self.assertEqual(self.submit("opus/medium"), 1)
        self.assertFalse(self.submit("compare/medium"))
        with factory.database() as db:
            self.assertEqual(
                db.execute("select count(*) from codex_jobs").fetchone()[0], 1
            )
        dispatch.claim(False, True, catalog=CODEX)
        for route in (
            "astra/medium",
            "astra-fast/medium",
            "opus/unknown",
            "new/medium",
            "compare/high",
        ):
            with self.assertRaises(ValueError):
                self.submit(route)

    def test_accounting_and_no_double_count(self):
        claude = runtime.claude_report(
            "same",
            {
                "modelUsage": {"claude-opus-5-6": {}},
                "usage": {
                    "input_tokens": 12,
                    "cache_read_input_tokens": 5,
                    "cache_creation_input_tokens": 3,
                    "output_tokens": 9,
                },
                "total_cost_usd": 0.07,
            },
        )
        codex = runtime.codex_report(
            "same",
            b'{"type":"turn.completed","usage":{"input_tokens":20,"cached_input_tokens":5,"output_tokens":9,"reasoning_output_tokens":4}}',
            {"model": "astra"},
        )
        self.assertEqual(claude["prompt"], codex["prompt"])
        for m in [claude, codex]:
            self.assertEqual((m["input"], m["cached"], m["output"]), (20, 5, 9))
        self.assertNotIn("cost", models.measurement(codex))
        self.assertEqual(codex["source"], "cli")
        self.assertNotIn("input", models.measurement({"input": -9}))

    def test_version_mismatch(self):
        self.submit("opus/medium")
        job = dispatch.claim(provider="claude", catalog=CLAUDE)
        dispatch.finish(
            job["id"],
            job["ticket"],
            "wrong",
            True,
            "Claude",
            "claude",
            {"version": "other"},
        )
        self.assertIn("feilet", dispatch.panel("csrf"))
        self.assertNotIn("wrong", dispatch.panel("csrf"))

    def test_history_and_identical_inputs(self):
        for i in range(3):
            self.assertEqual(self.submit("compare/medium"), 3)
            for key, score in [("opus", 3), ("astra", 4), ("fable", 5)]:
                provider, version = models.MODELS[key]
                job = dispatch.claim(
                    provider=provider, catalog=CLAUDE if provider == "claude" else CODEX
                )
                self.assertEqual(job["model"], key)
                usage = {
                    "version": version,
                    "input": 15,
                    "output": 3,
                    "cached": 5,
                    "prompt": str(i) * 64,
                }
                dispatch.finish(
                    job["id"],
                    job["ticket"],
                    "test",
                    True,
                    "Claude" if provider == "claude" else "ChatGPT",
                    provider,
                    usage,
                )
                dispatch.request(PROJECT, "backend", "", f"rate/{job['id']}/{score}")
            with factory.database() as db:
                self.assertEqual(
                    models.comparison(db, job["batch"]), "Identisk oppgavetekst"
                )
                self.assertEqual(
                    models.ranked(
                        db, PROJECT, "backend", "medium", list(models.MODELS)
                    ),
                    "fable" if i == 2 else None,
                )
        self.assertEqual(self.submit("history/medium"), 1)
        self.assertEqual(
            dispatch.claim(provider="claude", catalog=CLAUDE)["model"], "fable"
        )
        self.assertIn("Tokens inn 15", dispatch.panel("token"))
        with factory.database() as db:
            self.assertEqual(sum(r["incoming"] for r in models.summary(db)), 135)
            db.execute("update codex_jobs set metrics=NULL where id=?", (job["id"],))
            self.assertEqual(models.comparison(db, job["batch"]), "Ufullstendig")
            self.assertIsNone(
                models.ranked(db, PROJECT, "backend", "medium", list(models.MODELS))
            )
