import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import factory
import portfolio


class TestPortfolio(TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(factory, "HOME", Path(tmp)))

    def test_close_and_delayed_delivery(self):
        def event(state, day):
            portfolio.update(
                {
                    "repository": {"owner": {"id": 1}, "full_name": "birgerlie/Day2"},
                    "pull_request": {
                        "number": 5,
                        "state": state,
                        "updated_at": f"2026-12-{day}T01:00:00Z",
                        "title": "<b>user</b>",
                        "mergeable": False,
                    },
                }
            )

        event("open", 10)
        self.assertIn("konflikten", portfolio.render())
        self.assertIn("&lt;b&gt;", portfolio.render())
        event("closed", 12)
        event("open", 11)
        self.assertFalse(portfolio.portfolio()["birgerlie/Day2"]["items"])
        event("open", 13)
        self.assertEqual(len(portfolio.portfolio()["birgerlie/Day2"]["items"]), 1)

    def test_scope_and_ci(self):
        import json

        import teams

        repo = "birgerlie/Day2"
        with factory.database() as db:
            portfolio.storage(db)
            for key in [repo, "birgerlie/other"]:
                db.execute(
                    "INSERT INTO portfolio VALUES (?,?,?)",
                    (
                        key,
                        json.dumps(
                            {"items": [{"number": 1, "sha": "abc", "pr": True}]}
                        ),
                        "today",
                    ),
                )
        event = {
            "repository": {"full_name": repo},
            "check_run": {
                "id": 8,
                "name": "test",
                "status": "completed",
                "conclusion": "failure",
                "head_sha": "abc",
            },
        }
        teams.receive(event)
        teams.receive(event)
        self.assertEqual(list(portfolio.portfolio()), [repo])
        self.assertEqual(teams.team(repo)["open_prs"][0]["ci"]["state"], "Feil")
        self.assertEqual(len(factory.inbox(repo)), 1)
        event["check_run"]["head_sha"] = "xyz"
        event["check_run"]["conclusion"] = "success"
        teams.receive(event)
        self.assertEqual(teams.team(repo)["open_prs"][0]["ci"]["state"], "Feil")
        self.assertNotEqual(teams.classify({}), "Bestått")
        self.assertNotEqual(teams.classify({"test": "success"}, True), "Bestått")
