import os
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from starlette.applications import Starlette
from starlette.testclient import TestClient

import factory as f
import outreach


class TestOutreach(unittest.TestCase):
    def setUp(self):
        self.key = secrets.token_urlsafe()
        self.project = "birgerlie/CNE"
        self.url = "https://testserver"
        self.data = {
            "project": self.project,
            "feature": "Pilot",
            "user_ref": "test-person-unique",
            "event_id": "event-134",
        }
        self.enterContext(
            patch.object(
                f, "HOME", Path(self.enterContext(tempfile.TemporaryDirectory()))
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                SESSION_KEY=secrets.token_hex(),
                FACTORY_URL=self.url,
                CF_FEEDBACK_KEY_CNE=self.key,
                CF_FEEDBACK_KEY_DAY2=secrets.token_hex(),
            )
        )
        self.client = self.enterContext(
            TestClient(Starlette(routes=outreach.routes), base_url=self.url)
        )
        self.mock = Mock()
        self.enterContext(patch.dict("sys.modules", requestflow=self.mock))

    def create(self, **kwargs):
        return self.client.post(
            "/ask/offer",
            json={**self.data, **kwargs},
            headers={"Authorization": "Bearer " + self.key},
        )

    def test_project_isolation(self):
        self.assertEqual(self.create(project="birgerlie/Day2").status_code, 403)
        self.assertEqual(self.create(project="outsider/CNE").status_code, 403)
        self.assertEqual(
            self.client.post("/ask/offer", json=self.data).status_code, 403
        )
        self.assertNotEqual(
            outreach.user_key(self.project, "demo"),
            outreach.user_key("birgerlie/Day2", "demo"),
        )
        self.assertEqual(self.create(user_ref="demo@example.org").status_code, 400)
        with patch.object(outreach, "PER_MINUTE", 1):
            self.assertEqual(self.create().status_code, 200)
            self.assertEqual(
                self.create(event_id="other", user_ref="other").status_code, 429
            )

    def test_cooldown_and_expiry(self):
        path = self.create().json()["path"]
        self.assertIsNone(
            self.create(event_id="second", feature="other").json()["path"]
        )
        with patch("outreach.time.time", return_value=time.time() + 8 * 86400):
            self.assertEqual(self.client.get(path).status_code, 410)
            self.assertIsNone(self.create().json()["path"])
            self.assertTrue(self.create(event_id="second").json()["path"])

    def test_private_single_use(self):
        path = self.create().json()["path"]
        self.assertIn("Pilot", self.client.get(path).text)
        with f.database() as db:
            serialized = "".join(db.iterdump())
            for ref in [
                path.split("/")[-1],
                self.data["user_ref"],
                self.data["event_id"],
            ]:
                self.assertNotIn(ref, serialized)
        headers = {"Origin": self.url}
        self.assertEqual(
            self.client.post(path, data={"answer": "yes"}).status_code, 403
        )
        self.assertEqual(
            self.client.post(
                path, data={"answer": "yes", "note": "a" * 301}, headers=headers
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                path, data={"answer": "partial", "note": "Hello"}, headers=headers
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(path, data={"answer": "no"}, headers=headers).status_code,
            410,
        )
        self.mock.submit.assert_called_once()
        args = self.mock.submit.call_args.args
        self.assertIn("Hello", args[3])
        self.assertEqual(
            args[5], outreach.user_key(self.project, self.data["user_ref"])
        )

    def test_submit_rolls_back(self):
        def error(db, *_):
            db.execute("INSERT INTO events(kind) VALUES('temptest')")
            raise ValueError("failed")

        path = self.create().json()["path"]
        self.mock.submit.side_effect = error
        with self.assertRaises(ValueError):
            self.client.post(path, data={"answer": "yes"}, headers={"Origin": self.url})
        with f.database() as db:
            self.assertFalse(db.execute("SELECT * FROM events").fetchall())
        self.mock.submit.side_effect = None
        self.assertEqual(
            self.client.post(
                path, data={"answer": "yes"}, headers={"Origin": self.url}
            ).status_code,
            200,
        )
