import json
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

import dispatch
import factory as f
import outreach
import pilotgate
import requestflow as flow


class Loop(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.object(
                f, "HOME", Path(self.enterContext(tempfile.TemporaryDirectory()))
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                SESSION_KEY=secrets.token_hex(),
                FACTORY_URL="https://testserver",
                CF_FEEDBACK_KEY_CNE="a" * 32,
                CF_BUILD_KEY_CNE="b" * 32,
            )
        )
        self.c = self.enterContext(
            TestClient(
                Starlette(
                    routes=[
                        *outreach.routes,
                        *pilotgate.routes,
                        Route("/pilot/ready", flow.ready, methods=["POST"]),
                    ]
                ),
                base_url="https://testserver",
            )
        )
        self.c.headers.update(
            {"Authorization": "Bearer " + "a" * 32, "Origin": "https://testserver"}
        )
        self.base = {
            "project": "birgerlie/CNE",
            "feature": "cart",
            "cohort_ref": "tenant1.manager",
            "user_ref": "X",
        }
        path = self.c.post("/ask/offer", json=self.base | {"event_id": "save1"}).json()[
            "path"
        ]
        self.assertEqual(
            self.c.post(path, data={"answer": "partial", "note": "<html>"}).status_code,
            200,
        )
        self.assertIn("&lt;html&gt;", flow.page("token"))
        self.base["version"] = "1" * 40
        with f.database() as db:
            db.execute("UPDATE switches SET enabled=1 WHERE key='auto'")

    def review(self, votes):
        for vote in votes:
            j = dispatch.claim()
            self.assertNotIn("user_key", flow.context(j))
            dispatch.finish(
                j["id"],
                j["ticket"],
                json.dumps(
                    {
                        "decision": vote,
                        "risk": "low",
                        "reason": "Reason",
                        "acceptance": "Test",
                    }
                ),
                True,
            )
        with f.database() as db:
            return flow.get(db, 1)["stage"]

    def ready(self):
        self.assertEqual(self.review(["build"] * 3), "build")
        data = {
            "project": self.base["project"],
            "feature": "cart",
            "version": self.base["version"],
            "request_id": 1,
            "ci": True,
            "rollback": True,
            "review": True,
            "isolated": True,
        }
        self.assertEqual(self.c.post("/pilot/ready", json=data).status_code, 403)
        headers = {"Authorization": "Bearer " + "b" * 32}
        self.assertEqual(
            self.c.post(
                "/pilot/ready", json=data | {"ci": False}, headers=headers
            ).status_code,
            400,
        )
        self.assertEqual(
            self.c.post("/pilot/ready", json=data, headers=headers).json()["attempt"], 1
        )

    def send(self, user, op="check", **kw):
        return self.c.post(
            "/pilot/" + op, json=self.base | {"user_ref": user, "attempt": 1} | kw
        ).json()["enabled" if op == "check" else "accepted"]

    def vote(self, user, value="better"):
        self.assertTrue(self.send(user))
        self.assertFalse(self.send(user, "feedback", outcome=value))
        self.assertTrue(self.send(user, "used"))
        self.assertTrue(self.send(user, "feedback", outcome=value))
        self.assertFalse(self.send(user, "feedback", outcome=value))

    def test_rollout(self):
        self.ready()
        self.assertFalse(self.send("Y"))
        self.vote("X")
        self.assertFalse(self.send("Y", cohort_ref="tenant2.manager"))
        self.assertFalse(self.send("Y", version="2" * 40))
        self.vote("Y")
        self.vote("Z")
        self.assertTrue(self.send("W"))
        self.assertFalse(self.send("V"))
        form = {"id": 1, "action": "release", "version": self.base["version"]}
        with self.assertRaises(ValueError):
            flow.change(form)
        self.vote("W")
        self.assertFalse(self.send("V"))
        self.assertIn("Åpne for alle", flow.page("token"))
        with self.assertRaises(ValueError):
            flow.change(form | {"version": "2" * 40})
        flow.change(form)
        self.assertTrue(self.send("V", cohort_ref="other"))
        flow.change({"id": 1, "action": "pause"})
        self.assertFalse(self.send("V"))
        self.assertFalse(self.send("X"))

    def test_stop(self):
        self.ready()
        self.vote("X")
        self.vote("Y", "same")
        self.assertFalse(self.send("X"))
        self.assertFalse(self.send("Z"))

    def test_reject(self):
        self.assertEqual(self.review(["reject"] * 3), "reject")

    def test_doubt(self):
        self.assertEqual(self.review(["build", "reject", "build"]), "ask")
