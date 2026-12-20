import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dispatch
import factory


class TestDispatch(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(factory, "HOME", Path(root)))

    def test_limit(self):
        for project, mode in [("other", "qa"), ("birgerlie/CNE", "deploy")]:
            with self.assertRaises(ValueError):
                dispatch.request(project, mode)
        self.assertEqual(dispatch.claim(), {})

    def test_claim(self):
        self.assertTrue(dispatch.request("birgerlie/CNE", "qa"))
        self.assertFalse(dispatch.request("birgerlie/CNE", "qa"))
        job = dispatch.claim()
        self.assertFalse(dispatch.claim())
        with self.assertRaises(ValueError):
            dispatch.finish(job["id"], "bad", "not mine", True)
        dispatch.finish(job["id"], job["ticket"], "<script>echo</script>", True)
        self.assertIn("&lt;script&gt;", dispatch.panel("x"))
        with self.assertRaises(ValueError):
            dispatch.finish(job["id"], job["ticket"], "again", True)
        self.assertEqual(len(factory.inbox("birgerlie/CNE")), 1)

    def test_roles_and_limits(self):
        import json
        import os

        import build_roles

        self.assertEqual(
            build_roles.bundle(), json.loads(Path("runner/roles.json").read_text())
        )
        self.assertEqual(len(dispatch.MODES), 21)
        self.assertEqual(dispatch.request("birgerlie/CNE", "team"), 4)
        self.assertTrue(dispatch.claim())
        with factory.database() as db:
            db.execute("UPDATE switches SET enabled=1 WHERE key='auto'")
        with patch.dict(os.environ, RUNNER_KEY="x" * 48):
            for i in [0, 0, 1, 2, 3, 4, 5, 6]:
                dispatch.automatic("birgerlie/CNE", "qa", str(i), "ci")
        with factory.database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM triggers").fetchone()[0], 5
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM codex_jobs").fetchone()[0], 9
            )

    def test_api_choice(self):
        from runner import worker

        job = {"preference": "auto"}
        with patch.object(worker, "analyze", return_value="ok") as call:
            self.assertEqual(worker.run_job(job, True, True)[2], "ChatGPT")
            self.assertEqual(worker.run_job(job, False, True)[2], "API-reserve")
            self.assertFalse(worker.run_job(job, False, False)[1])
            self.assertEqual(
                worker.run_job({"preference": "api"}, True, True)[2], "API"
            )
            self.assertEqual(call.call_count, 3)
        with patch.object(
            worker, "analyze", side_effect=[worker.SessionExpired(), "ok"]
        ) as call:
            self.assertEqual(
                worker.run_job(job, True, True), ("ok", True, "API-reserve")
            )
            self.assertEqual(call.call_count, 2)
        with patch.object(worker, "analyze", side_effect=RuntimeError) as call:
            self.assertFalse(worker.run_job(job, True, True)[1])
            self.assertEqual(call.call_count, 1)
        self.assertFalse(worker.auth_error(b"429 Too Many Requests"))
        self.assertTrue(worker.auth_error(b"refresh_token_expired"))

    def test_queue_waits_for_access(self):
        dispatch.request("birgerlie/CNE", "qa", preference="api")
        self.assertFalse(dispatch.claim(False, False))
        self.assertFalse(dispatch.claim(True, False))
        job = dispatch.claim(False, True)
        self.assertEqual(job["preference"], "api")
        dispatch.finish(job["id"], job["ticket"], "ok", True, "API")
        self.assertIn("ferdig · API", dispatch.panel("x"))

    def test_forum(self):
        import forum

        thread = {
            "channel": "Felles",
            "topic": "Hva er viktigst?",
            "project": "birgerlie/CNE",
        }
        forum.respond({**thread, "action": "question", "body": "Kan vi teste i dag?"})
        forum.respond({**thread, "action": "invite", "role": "research"})
        job = dispatch.claim()
        self.assertEqual(job["discussion"], "Felles")
        dispatch.finish(job["id"], job["ticket"], "Sjekk en <test>", True, "ChatGPT")
        self.assertEqual(
            forum.forum("Felles", thread["topic"])[0]["actor"], "codex-research"
        )
        self.assertIn("&lt;test&gt;", forum.render("token"))
        self.assertIn("Nora", forum.render("token"))
        with self.assertRaises(ValueError):
            factory.post("Felles", "codex-research", "all", "test", "decision", "feil")

    def test_board_receipts(self):
        import board
        import forum

        f = factory
        first = f.post("Felles", "codex", "all", "morgen", "standup", "Les meg")
        f.post("birgerlie/CNE", "codex", "all", "morgen", "standup", "CNE")
        f.post("birgerlie/Day2", "codex", "all", "morgen", "standup", "Day2")
        board.update(
            {"event": first, "role": "qa", "action": "assign", "body": "Test før pilot"}
        )
        dispatch.request("birgerlie/CNE", "qa")
        job = dispatch.claim()
        self.assertEqual({x["body"] for x in board.context(job)}, {"Les meg", "CNE"})
        self.assertFalse(board.board("birgerlie/CNE")[-1]["steps"][0]["received"])
        dispatch.finish(job["id"], job["ticket"], "Vurdert", True)
        step = board.board("birgerlie/CNE")[-1]["steps"][0]
        self.assertTrue(step["received"])
        self.assertFalse(step["completed"])
        board.update(
            {
                "event": first,
                "role": "qa",
                "action": "complete",
                "revision": step["revision"],
            }
        )
        self.assertIn("Fulgt opp", forum.render("token"))
