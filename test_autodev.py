import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import autodev as a
import dispatch
import factory as f
import requestflow as flow
import viewspec

SOURCE = '<section source="pilots"><h2>Forsøk</h2><p>{count}</p><groups><h3>{project}</h3><rows><p>{title} {status} {next} <a href="{url}">Les</a></p></rows></groups><empty>Tomt</empty></section>'


class Templates(unittest.TestCase):
    def test_ci_candidate(self):
        path = Path(__file__).with_name("candidate.xml")
        self.assertIn(
            viewspec.validate(path.read_text() if path.exists() else SOURCE),
            viewspec.SOURCES,
        )

    def test_limits(self):
        for x in [
            "<script/>",
            "<!DOCTYPE x>",
            "<style/>",
            "{secret}",
            '<a href="https://bad"/>',
            '<p onclick="run"/>',
        ]:
            with self.assertRaises(ValueError):
                viewspec.validate(SOURCE.replace("{next}", x))


class Automation(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.object(
                f, "HOME", Path(self.enterContext(tempfile.TemporaryDirectory()))
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                SESSION_KEY="s" * 40,
                GITHUB_OWNER_ID="12",
                RAILWAY_GIT_COMMIT_SHA="b" * 40,
            )
        )
        self.db = self.enterContext(f.database())
        self.id = a.submit(self.db, "Vis pilotene", "a" * 32, "pilots")
        self.job = a.claim(self.db)
        self.auth = {"id": self.id, "token": self.job["token"]}
        self.db.commit()
        self.claims = {"sha": "c" * 40, "run_id": "27", "ref": "refs/heads/cf-pilot/1"}

    def votes(self, last):
        votes = {
            r: json.dumps(
                {
                    "decision": last if r == "product" else "build",
                    "risk": "low",
                    "reason": "ok",
                    "acceptance": "show",
                }
            )
            for r in a.ROLES
        }
        return a.update(self.db, self.auth | {"op": "votes", "votes": votes})["build"]

    def candidate(self, xml):
        return self.auth | {
            "op": "candidate",
            "source": xml,
            "base": self.job["base"],
            "sha": self.claims["sha"],
            "review": {"approve": True, "reason": "ok"},
        }

    def test_source_matrix(self):
        self.assertEqual(self.job["expected_source"], "pilots")
        self.assertTrue(self.votes("build"))
        for expected in viewspec.SOURCES:
            for actual in viewspec.SOURCES:
                with self.subTest(expected=expected, actual=actual):
                    self.db.execute("SAVEPOINT candidate")
                    self.db.execute(
                        "UPDATE requests SET expected_source=?", (expected,)
                    )
                    xml = SOURCE.replace("pilots", actual)
                    if expected == actual:
                        a.update(self.db, self.candidate(xml))
                        a.activate(self.db, self.claims, xml)
                        self.assertIsNotNone(a.live(self.db))
                    else:
                        with self.assertRaises(ValueError):
                            a.update(self.db, self.candidate(xml))
                        self.db.execute(
                            "UPDATE auto_views SET phase='ci',source=?,sha=?,base=?",
                            (xml, self.claims["sha"], self.job["base"]),
                        )
                        with self.assertRaises(ValueError):
                            a.activate(self.db, self.claims, xml)
                        self.assertFalse(
                            self.db.execute("SELECT 1 FROM pilot_trials").fetchone()
                        )
                    self.db.execute("ROLLBACK TO candidate")
                    self.db.execute("RELEASE candidate")

    def test_rollback_on_interrupted_activation(self):
        self.assertTrue(self.votes("build"))
        a.update(self.db, self.candidate(SOURCE))
        self.db.commit()
        with self.assertRaises(RuntimeError), f.database() as db:
            db.execute("BEGIN IMMEDIATE")
            with patch("buildqueue.done", side_effect=RuntimeError):
                a.activate(db, self.claims, SOURCE)
        self.assertEqual(flow.get(self.db, self.id)["stage"], "build")
        for table in ("pilot_trials", "participants"):
            self.assertEqual(
                self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0
            )

    def test_competing_activations(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        self.assertTrue(self.votes("build"))
        a.update(self.db, self.candidate(SOURCE))
        self.db.commit()
        barrier = Barrier(2)

        def activate(_):
            with f.database() as db:
                barrier.wait(timeout=5)
                db.execute("BEGIN IMMEDIATE")
                a.activate(db, self.claims, SOURCE)
                return a.live(db)["attempt"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(activate, range(2))), [1, 1])
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM participants").fetchone()[0], 1
        )

    def test_missing_source(self):
        for source in (None, "", "other"):
            with self.assertRaisesRegex(ValueError, "datakilde"):
                a.submit(self.db, "test", "b" * 32, source)
        self.db.execute("UPDATE requests SET expected_source=NULL")
        a.expire(self.db)
        self.assertEqual(flow.get(self.db, self.id)["stage"], "ask")

    def test_worker_stops_before_review_or_push_for_wrong_source(self):
        import devworker

        votes = json.dumps(
            {
                "decision": "build",
                "risk": "low",
                "reason": "ok",
                "acceptance": "Vis aktive piloter",
            }
        )

        def generate(role, task, order):
            if order.get("expected_source") != "pilots":
                raise AssertionError("Missing selected source")
            return votes if role in a.ROLES else SOURCE.replace("pilots", "ci")

        with (
            patch.object(devworker, "generate", side_effect=generate) as model,
            patch.object(devworker, "rpc", return_value={"build": True}) as rpc,
            patch.object(devworker, "git") as git,
        ):
            devworker.develop(self.job)
        self.assertEqual(
            [call.args[0] for call in model.call_args_list][-1], "frontend"
        )
        self.assertEqual(
            [call.kwargs["op"] for call in rpc.call_args_list], ["votes", "fail"]
        )
        git.assert_not_called()

    def test_reject_wrong_source(self):
        self.assertTrue(self.votes("build"))
        with self.assertRaises(ValueError):
            a.update(self.db, self.candidate(SOURCE.replace("pilots", "ci")))

    def test_all_acceptance_criteria_survive(self):
        for length in (599, 600):
            self.db.execute("SAVEPOINT criteria")
            self.db.execute("UPDATE requests SET body=?", ("x" * length,))
            votes = {
                role: json.dumps(
                    dict(
                        decision="build",
                        risk="low",
                        reason="r" * 240,
                        acceptance="test " * 80 + role,
                    )
                )
                for role in reversed(a.ROLES)
            }
            a.update(self.db, self.auth | {"op": "votes", "votes": votes})
            task = self.db.execute(
                "SELECT body FROM events WHERE kind='task'"
            ).fetchone()
            criteria = json.loads(task[0])["acceptance_criteria"]
            self.assertEqual(len(criteria), 3)
            self.assertEqual(
                {c["role"]: c["text"] for c in criteria},
                {r: "test " * 80 + r for r in votes},
            )
            self.assertEqual(len({c["id"] for c in criteria}), 3)
            self.db.execute("ROLLBACK TO criteria")
            self.db.execute("RELEASE criteria")

    def test_legacy_columns_upgrade_without_data_loss(self):
        self.db.execute("ALTER TABLE requests DROP COLUMN expected_source")
        self.db.execute("ALTER TABLE assessments DROP COLUMN acceptance")
        a.init(self.db)
        a.init(self.db)
        self.assertEqual(flow.get(self.db, self.id)["body"], "Vis pilotene")
        a.expire(self.db)
        self.assertEqual(flow.get(self.db, self.id)["stage"], "ask")

    def test_uncertain(self):
        self.assertFalse(self.votes("reject"))
        self.assertEqual(flow.get(self.db, self.id)["stage"], "ask")
        self.assertFalse(a.claim(self.db))

    def test_expiry(self):
        self.db.execute("UPDATE auto_views SET expires=0")
        a.expire(self.db)
        self.assertEqual(flow.get(self.db, self.id)["stage"], "ask")

    def test_role_separation(self):
        self.assertFalse(a.claim(self.db))
        self.db.commit()
        self.assertFalse(dispatch.claim())
        with self.assertRaises(ValueError):
            a.update(self.db, self.auth | {"token": "other", "op": "fail"})

    def test_closed_loop(self):
        self.assertTrue(self.votes("build"))
        a.update(
            self.db,
            self.auth
            | {
                "op": "candidate",
                "source": SOURCE,
                "base": self.job["base"],
                "sha": self.claims["sha"],
                "review": {"approve": True, "reason": "ok"},
            },
        )
        self.assertFalse(a.live(self.db))
        with self.assertRaises(ValueError):
            a.activate(self.db, self.claims, SOURCE + " ")
        with self.assertRaises(ValueError):
            a.activate(self.db, self.claims | {"sha": "f" * 40}, SOURCE)
        a.activate(self.db, self.claims, SOURCE)
        self.db.commit()
        self.assertIn("Prøv visningen", a.panel("t"))
        with patch.dict(os.environ, GITHUB_OWNER_ID="32"):
            self.assertNotIn("Prøv visningen", a.panel("t"))
        form = {"attempt": "1", "action": "better"}
        with self.assertRaises(ValueError):
            a.action(form)
        a.action(form | {"action": "open"})
        self.assertIn("Prøv og gi svar", a.panel("t"))
        a.action(form)
        self.assertIn("Vent på gruppen", a.panel("t"))
        with self.assertRaises(ValueError):
            a.action(form)
        flow.change({"id": "1", "action": "pause"})
        a.activate(self.db, self.claims, SOURCE)
        self.assertFalse(a.live(self.db))
