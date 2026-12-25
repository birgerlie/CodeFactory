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

    def test_status_contract(self):
        import teams

        for jobs, partial, expected in [
            ({}, False, "Ingen resultat"),
            ({"lint": "success"}, False, "Bestått"),
            ({"lint": "success"}, True, "Ufullstendig"),
            ({"lint": "pending"}, False, "Pågår"),
            ({"lint": "cancelled"}, False, "Avbrutt eller ukjent"),
            ({"lint": "failure", "build": "pending"}, True, "Feil"),
        ]:
            with self.subTest(jobs=jobs, partial=partial):
                self.assertEqual(teams.classify(jobs, partial), expected)
        self.assertEqual(teams.badge({}), "CI · Ukjent")
        ci = {"state": "Feil", "jobs": {"check · 8 · lint": "failure"}}
        self.assertEqual(teams.badge({"ci": ci}), "CI · Feil · lint")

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


class TestCheckIntegration(TestCase):
    def test_github_checks_bind_status_to_revision(self):
        import asyncio

        import httpx

        import ci_status
        import teams

        def reply(request):
            if request.url.path.endswith("/main/check-runs"):
                row = {"id": 7, "name": "build", "head_sha": "abc", "conclusion": "success"}
                return httpx.Response(200, json={"total_count": 1, "check_runs": [row]})
            self.assertTrue(request.url.path.endswith("/abc/status"))
            return httpx.Response(503)

        async def run():
            repos = {"example/project": {"branch": "main", "items": []}}
            async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
                await ci_status.enrich(client, repos)
            return repos["example/project"]

        repo = asyncio.run(run())
        self.assertEqual(repo["ci"]["sha"], "abc")
        self.assertEqual(teams.badge(repo), "CI · Ufullstendig")
        self.assertIs(teams.enrich, ci_status.enrich)
