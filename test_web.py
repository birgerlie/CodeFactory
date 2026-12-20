import hashlib
import hmac
import importlib
import json
import os
import re
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from starlette.testclient import TestClient

import factory as f


class WebTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.enterContext(patch.object(f, "HOME", Path(d.name)))
        self.enterContext(
            patch.dict(
                os.environ,
                FACTORY_URL="https://testserver",
                SESSION_KEY=secrets.token_hex(32),
                FACTORY_AGENT_KEY=secrets.token_hex(32),
                GITHUB_OWNER_ID="42",
            )
        )
        import web

        self.web = importlib.reload(web)
        self.enterContext(patch.object(web, "CREDS", Path(d.name) / "test.json"))
        self.client = self.enterContext(
            TestClient(web.app, base_url=web.URL, follow_redirects=False)
        )

    def test_gate(self):
        c = self.client
        self.assertEqual(c.post("/owner").status_code, 403)
        self.assertEqual(c.post("/mcp").status_code, 403)
        self.assertEqual(c.get("/register?code=abcde&state=unknown").status_code, 403)
        self.web.CREDS.write_text(
            json.dumps({"client_id": "abc", "client_secret": "abc"})
        )
        loc = c.get("/login").headers["location"]
        self.assertIn("code_challenge_method=S256", loc)
        self.assertIn("state=", loc)
        self.assertEqual(c.get("/callback?code=123&state=bad").status_code, 403)

    def test_identity(self):
        self.web.CREDS.write_text("{} ")
        mock = Mock()
        mock.authorize_access_token = AsyncMock(return_value={})
        user = Mock()
        mock.get = AsyncMock(return_value=user)
        with (
            patch.object(self.web, "creds", return_value={"client_id": "test"}),
            patch.object(self.web, "oauth", return_value=mock),
        ):
            user.json.return_value = {"id": 41}
            self.assertEqual(self.client.get("/callback").status_code, 403)
            user.json.return_value = {"id": 42}
            self.assertEqual(self.client.get("/callback").status_code, 303)
            csrf = re.search('name="csrf" value="([^"]+)', self.client.get("/").text)[1]
            g = f.goal("p", "qa", "goal", "u", "x", "y", "z", "brief")
            data = {
                "csrf": csrf,
                "project": "p",
                "node": g,
                "kind": "decision",
                "body": "ok",
            }
            self.assertEqual(self.client.post("/owner", data=data).status_code, 403)
            self.assertEqual(
                self.client.post(
                    "/owner", data=data, headers={"Origin": self.web.URL}
                ).status_code,
                303,
            )
            self.assertEqual(f.inbox("p")[-1]["actor"], "birger")

    def test_hook(self):
        self.web.CREDS.write_text('{"webhook_secret":"key"}')
        raw = json.dumps(
            {
                "repository": {"full_name": "birgerlie/Day2", "owner": {"id": 42}},
                "action": "opened",
                "issue": {
                    "node_id": "A",
                    "body": "hello",
                    "html_url": "https://example.org",
                },
            }
        ).encode()
        self.assertEqual(self.client.post("/hook", content=raw).status_code, 403)
        for _ in range(2):
            response = self.client.post(
                "/hook",
                content=raw,
                headers={
                    "x-hub-signature-256": "sha256="
                    + hmac.new(b"key", raw, hashlib.sha256).hexdigest()
                },
            )
            self.assertEqual(response.status_code, 200)
        self.assertEqual(len(f.inbox("birgerlie/Day2")), 1)

    def test_railway(self):
        self.assertEqual(
            self.client.post("/runner", json={"op": "claim"}).status_code, 403
        )
        import dispatch

        dispatch.request("birgerlie/CNE", "qa")
        with patch.dict(os.environ, RUNNER_KEY="y" * 40):
            headers = {"Authorization": "Bearer " + "y" * 40}
            job = self.client.post(
                "/runner", json={"op": "claim"}, headers=headers
            ).json()
            self.assertEqual(job["context"]["project"], "birgerlie/CNE")
            r = self.client.post(
                "/runner",
                json={
                    "op": "finish",
                    "ticket": job["ticket"],
                    "id": job["id"],
                    "ok": True,
                    "body": "test",
                },
                headers=headers,
            )
            self.assertEqual(r.status_code, 200)
            self.assertEqual(f.inbox("birgerlie/CNE")[0]["actor"], "codex-qa")

    def test_pulse(self):
        from discovery import GAME, PROJECT, report

        self.assertEqual(self.client.get("/dot").status_code, 403)
        headers = {"origin": GAME}
        data = {"answer": "help", "mode": "room", "hurdle": "keys", "id": "a" * 36}
        self.assertEqual(self.client.post("/pulse", json=data).status_code, 403)
        for _ in range(2):
            self.assertEqual(
                self.client.post("/pulse", json=data, headers=headers).status_code, 200
            )
        self.assertEqual(report(PROJECT)["responses_30d"][0]["responses"], 1)
        self.assertEqual(
            self.client.post(
                "/pulse", json={**data, "note": "secret"}, headers=headers
            ).status_code,
            400,
        )
