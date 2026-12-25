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

    def test_provider_queue_migration_and_isolation(self):
        project = "birgerlie/CNE"
        with factory.database() as db:
            db.execute("""CREATE TABLE codex_jobs(
                id INTEGER PRIMARY KEY, project TEXT,mode TEXT, focus TEXT,
                state TEXT DEFAULT 'venter',created TEXT DEFAULT CURRENT_TIMESTAMP,
                started TEXT,ticket TEXT,result TEXT)""")
            db.execute(
                "INSERT INTO codex_jobs(project,mode) VALUES(?,'qa')", (project,)
            )
        self.assertFalse(dispatch.claim(provider="claude"))
        self.assertFalse(dispatch.request(project, "qa"))
        self.assertTrue(dispatch.request(project, "qa", preference="claude"))
        self.assertFalse(dispatch.request(project, "qa", provider="claude"))
        self.assertFalse(dispatch.claim(False, False, "claude"))
        job = dispatch.claim(provider="claude")
        self.assertEqual(job["provider"], "claude")
        self.assertFalse(dispatch.claim(provider="claude"))
        self.assertEqual(dispatch.claim()["id"], 1)
        with self.assertRaises(ValueError):
            dispatch.finish(job["id"], job["ticket"], "wrong", True, "ChatGPT")
        dispatch.finish(job["id"], job["ticket"], "right", True, "Claude", "claude")
        self.assertEqual(factory.inbox(project)[0]["actor"], "claude-qa")
        self.assertIn("ferdig · Claude", dispatch.panel("token"))
        with self.assertRaises(ValueError):
            dispatch.request(project, "qa", provider="unknown")
        with self.assertRaises(ValueError):
            dispatch.request(project, "qa", provider="claude", preference="api")

    def test_claude_forum_and_heartbeat(self):
        import forum
        import voice

        project = "birgerlie/CNE"
        dispatch.claim()
        dispatch.claim(False, False, "claude")
        self.assertIn("ChatGPT tilkoblet", dispatch.panel("t"))
        forum.respond(
            {
                "channel": project,
                "topic": "test",
                "role": "qa",
                "action": "invite",
                "provider": "claude",
            }
        )
        self.assertFalse(dispatch.claim())
        job = dispatch.claim(provider="claude")
        dispatch.finish(job["id"], job["ticket"], "example", True, "Claude", "claude")
        self.assertEqual(forum.forum(project, "test")[0]["actor"], "claude-qa")
        self.assertEqual(voice.speaker("claude-qa"), "qa")
        self.assertIn("· Claude", forum.render("t"))

    def test_claude_process_isolation(self):
        import os

        from runner import claude_worker as claude

        job = {
            "project": "birgerlie/CNE",
            "mode": "qa",
            "context": {"item": "synthetic"},
        }
        with (
            patch.dict(os.environ, RUNNER_KEY="test", ANTHROPIC_API_KEY="test"),
            patch.object(claude.subprocess, "run") as run,
        ):
            run.return_value.stdout = b'{"type":"result","subtype":"success","is_error":false,"result":"example"}'
            self.assertEqual(claude.analyze(job), "example")
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[cmd.index("--tools") + 1], "")
            self.assertIn("--safe-mode", cmd)
            self.assertNotIn("RUNNER_KEY", run.call_args.kwargs["env"])
            self.assertNotIn("ANTHROPIC_API_KEY", run.call_args.kwargs["env"])
            run.return_value.stdout = (
                b'{"type":"result","is_error":true,"result":"denied"}'
            )
            with self.assertRaises(ValueError):
                claude.analyze(job)
