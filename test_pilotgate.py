import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from starlette.applications import Starlette
from starlette.testclient import TestClient

import factory
import pilotgate as gate


def key(project, user):
    return hashlib.sha256(f"{project}/{user}".encode()).hexdigest()


class Trials(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(factory, "HOME", Path(folder)))
        mock = SimpleNamespace(
            user_key=key,
            authorized=lambda req, p: req.headers.get("Authorization") == "test-" + p,
        )
        self.enterContext(patch.dict("sys.modules", {"outreach": mock}))
        self.client = self.enterContext(TestClient(Starlette(routes=gate.routes)))
        self.client.headers["Authorization"] = "test-shop"
        self.data = {
            "project": "shop",
            "feature": "gift",
            "user_ref": "one-pilot",
            "version": "v1",
        }

    def arm(self, req=1, user="one-pilot", version="v1"):
        with factory.database() as db:
            return gate.arm(db, req, "shop", "gift", key("shop", user), version)

    def send(self, path="check", **kw):
        return self.client.post("/pilot/" + path, json=self.data | kw).json()

    def test_deadline_and_pause(self):
        trial = dict(paused=0, expires_at=100)
        self.assertEqual(gate.trial_status(trial, 99), "active")
        for now in (100, 101):
            self.assertEqual(gate.trial_status(trial, now), "expired")
        self.assertEqual(gate.trial_status(trial | {"paused": 1}, 100), "paused")

    def test_single_recipient(self):
        self.assertFalse(self.send()["enabled"])
        trial = self.arm()
        for field in self.data:
            self.assertFalse(self.send(**{field: "other"})["enabled"])
        self.assertEqual(self.send(), {"enabled": True, "attempt": trial})
        self.client.headers.clear()
        self.assertFalse(self.send()["enabled"])
        with factory.database() as db:
            self.assertEqual(gate.status(db, 1), "active")
            self.assertEqual(gate.status(db, 2), "off")
            self.assertNotIn(
                "one-pilot",
                str(tuple(db.execute("SELECT * FROM pilot_trials").fetchone())),
            )

    def test_one_vote_after_exposure(self):
        trial = self.arm()

        def vote(value, attempt=trial):
            return self.send("feedback", attempt=attempt, outcome=value)["accepted"]

        self.assertFalse(vote("better"))
        self.send()
        self.assertFalse(vote("unknown"))
        self.assertFalse(vote("better", trial + 1))
        self.assertFalse(
            self.send("feedback", attempt=trial, outcome="better", user_ref="other")[
                "accepted"
            ]
        )
        self.assertTrue(vote("worse"))
        self.assertFalse(vote("same"))
        with factory.database() as db:
            self.assertEqual(gate.results(db, 1)["outcome"], "worse")
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 0)

    def test_stop_and_replace(self):
        first = self.arm()
        self.send()
        second = self.arm(version="v2")
        self.assertFalse(self.send()["enabled"])
        self.assertNotEqual(first, second)
        self.data["version"] = "v2"
        self.assertTrue(self.send()["enabled"])
        self.assertFalse(
            self.send("feedback", attempt=first, outcome="same")["accepted"]
        )
        self.arm(req=2, user="two", version="v3")
        self.assertFalse(self.send()["enabled"])
        with factory.database() as db:
            self.assertEqual(gate.status(db, 1), "paused")
            gate.pause(db, 2)
        self.arm(req=2, user="two", version="v3")
        self.assertFalse(self.send(user_ref="two", version="v3")["enabled"])

    def test_expiry(self):
        with patch.object(gate.time, "time", return_value=100):
            self.arm()
            self.assertTrue(self.send()["enabled"])
        with patch.object(gate.time, "time", return_value=100 + 7 * 86400):
            self.assertFalse(self.send()["enabled"])
            with factory.database() as db:
                self.assertEqual(gate.status(db, 1), "expired")

    def test_no_internal_commit(self):
        with factory.database() as db:
            db.execute("BEGIN")
            gate.arm(db, 1, "shop", "gift", key("shop", "one-pilot"), "v1")
            db.rollback()
        self.assertFalse(self.send()["enabled"])
