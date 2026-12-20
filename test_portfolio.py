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
                    "repository": {"owner": {"id": 1}, "full_name": "demo/repo"},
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
        self.assertFalse(portfolio.portfolio()["demo/repo"]["items"])
        event("open", 13)
        self.assertEqual(len(portfolio.portfolio()["demo/repo"]["items"]), 1)
