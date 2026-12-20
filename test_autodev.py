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
        self.id = a.submit(self.db, "Vis pilotene", "a" * 32)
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
