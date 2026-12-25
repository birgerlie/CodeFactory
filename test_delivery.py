import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

import delivery as d
import factory as f
import requestflow as flow


class TestDelivery(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.object(
                f, "HOME", Path(self.enterContext(tempfile.TemporaryDirectory()))
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                SESSION_KEY="y" * 42,
                GITHUB_OWNER_ID="13",
                RAILWAY_GIT_COMMIT_SHA="f" * 40,
            )
        )
        self.enterContext(
            patch.object(
                d, "RELEASE", {"feature": d.FEATURE, "request_id": 1, "task": "task:60"}
            )
        )
        with f.database() as db:
            flow.submit(db, d.PROJECT, d.FEATURE, "request", "src", *d.identity())
            flow.build(db, flow.get(db, 1))
            db.execute("UPDATE requests SET task='task:60'")
            i = f.record(
                db, d.PROJECT, "<title>", "qa", "birger", "dissent", "<script>"
            )
            f.edge(db, i, "dissent:" + str(i), "challenges", "task:60")
            self.item = "d" + str(i)

    def arm(self):
        with f.database() as db:
            return d.activate(db, os.getenv("RAILWAY_GIT_COMMIT_SHA"), "123")

    def test_old_footprint_cannot_authorize_changed_code(self):
        old = "4d05c912b8281d6d4c38ef467e86cca5c069710ae5d0498f6d954075b207d24d"
        with patch.object(d, "footprint", return_value=old):
            self.assertEqual(self.arm(), 1)
        os.environ["RAILWAY_GIT_COMMIT_SHA"] = "a" * 40
        self.assertIsNone(self.arm())
        self.assertEqual(d.panel("c"), "")
        with f.database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM attestations").fetchone()[0], 1
            )

    def test_redeploy_and_stop(self):
        self.assertEqual(d.panel("c"), "")
        self.assertEqual(self.arm(), 1)
        os.environ["RAILWAY_GIT_COMMIT_SHA"] = "a" * 40
        self.assertEqual(d.panel("c"), "")
        with patch.object(d, "footprint", return_value="different"):
            self.assertIsNone(self.arm())
        self.assertEqual(self.arm(), 1)
        self.assertIn("&lt;title&gt;", d.panel("c"))
        with patch.dict(os.environ, GITHUB_OWNER_ID="14"):
            self.assertFalse(d.panel("c"))
        self.assertIn("&lt;script&gt;", d.detail("c", self.item, "1", True))
        with f.database() as db:
            self.assertTrue(d.active(db)["used"])
        d.action(
            {"kind": "resolve", "attempt": "1", "item": self.item, "body": "wait"}, "1"
        )
        self.assertFalse(f.graph(d.PROJECT, mode="dissent"))
        flow.change({"action": "pause", "id": "1"})
        self.assertIsNone(self.arm())
        with self.assertRaises(ValueError):
            d.detail("c", self.item, "1")
        self.assertTrue(any(x["relation"] == "rulesOn" for x in f.graph(d.PROJECT)))

    def test_reviewed_replacement_is_a_fresh_trial(self):
        original = self.arm()
        with f.database() as db:
            previous = flow.get(db, 1)
            replacement = flow.submit(
                db,
                d.PROJECT,
                d.FEATURE,
                "Ny vurdering",
                "second",
                *d.identity(),
                local=True,
            )
            flow.build(db, flow.get(db, replacement))
            task = flow.get(db, replacement)["task"]
        os.environ["RAILWAY_GIT_COMMIT_SHA"] = "a" * 40
        with patch.object(
            d, "RELEASE", dict(feature=d.FEATURE, request_id=replacement, task=task)
        ):
            with self.assertRaises(ValueError):
                self.arm()
            with f.database() as db:
                flow.pilotgate.pause(db, previous["id"])
                flow.move(db, previous, "paused", "Erstattet etter ny vurdering")
            fresh = self.arm()
            self.assertNotEqual(fresh, original)
            self.assertEqual(self.arm(), fresh)
            with self.assertRaises(ValueError):
                d.detail("csrf", self.item, str(original), True)
            self.assertIn(f"attempt={fresh}", d.panel("csrf"))
            d.detail("csrf", self.item, str(fresh))
            with f.database() as db:
                self.assertEqual(flow.pilotgate.status(db, 1), "paused")
                self.assertFalse(d.active(db)["used"])
                self.assertIsNone(d.active(db)["answer"])
            d.action(
                {"kind": "rating", "attempt": str(fresh), "outcome": "same"}, str(fresh)
            )
            self.assertFalse(d.panel("csrf"))
            self.assertIsNone(self.arm())

    def test_user_feedback(self):
        self.arm()
        vote = {"kind": "rating", "attempt": "1", "outcome": "better"}
        with self.assertRaises(ValueError):
            d.action(vote, None)
        d.detail("c", self.item, "1", True)
        d.action(vote, "1")
        with f.database() as db:
            self.assertEqual(flow.get(db, 1)["stage"], "peers")
        with self.assertRaises(ValueError):
            d.action(vote, "1")

    def test_identity(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        keys = [
            json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
            | {"kid": "1"}
        ]
        now = int(time.time())
        claims = {
            "iss": d.ISS,
            "aud": d.AUD,
            "exp": now + 60,
            "iat": now,
            "nbf": now,
            "run_id": "1",
            "sha": "a" * 40,
            "repository": d.PROJECT,
            "repository_id": "1504454738",
            "event_name": "push",
            "ref": "refs/heads/main",
            "sub": "repo:birgerlie@369618/CodeFactory@1504454738:ref:refs/heads/main",
            "workflow_ref": d.PROJECT + "/.github/workflows/ci.yml@refs/heads/main",
        }

        def verify(**kw):
            return d.verify(
                jwt.encode(claims | kw, key, algorithm="RS256", headers={"kid": "1"}),
                keys,
            )

        self.assertEqual(verify(), claims)
        for attr in (
            "repository_id",
            "workflow_ref",
            "sub",
            "ref",
            "event_name",
            "repository",
            "sha",
        ):
            with self.assertRaises(ValueError):
                verify(**{attr: "wrong"})
