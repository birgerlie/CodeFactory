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

    def test_objective_owner_session_and_csrf(self):
        client = self.client
        self.assertEqual(client.get("/objectives").status_code, 403)
        self.assertEqual(client.get("/objectives", headers={"Authorization": "Bearer " + self.web.KEY}).status_code, 403)
        oauth = Mock()
        oauth.authorize_access_token = AsyncMock(return_value={})
        user = Mock()
        user.json.return_value = {"id": 42}
        oauth.get = AsyncMock(return_value=user)
        with (
            patch.object(self.web, "oauth", return_value=oauth),
            patch.object(self.web, "creds", return_value={"client_id": "test"}),
        ):
            self.assertEqual(client.get("/callback").status_code, 303)
        page = client.get("/objectives").text
        csrf = re.search('name="csrf" value="([^"]+)', page)[1]
        data = {"project": "birgerlie/CodeFactory", "action": "create",
                "key": "test-key", "title": "Root", "outcome": "Value", "metric": "Count",
                "why": "Reason", "constraints": "", "parent_id": ""}
        self.assertEqual(client.post("/objectives", data=data, headers={"Origin": self.web.URL}).status_code, 403)
        self.assertEqual(client.post("/objectives", data=data | {"csrf": csrf},
                                    headers={"Origin": self.web.URL}).status_code, 303)
        self.assertIn("Root", client.get("/objectives").text)

    def test_owner_selects_dashboard_source(self):
        oauth = Mock()
        oauth.authorize_access_token = AsyncMock(return_value={})
        user = Mock()
        user.json.return_value = {"id": 42}
        oauth.get = AsyncMock(return_value=user)
        with (
            patch.object(self.web, "oauth", return_value=oauth),
            patch.object(self.web, "creds", return_value={"client_id": "test"}),
        ):
            self.assertEqual(self.client.get("/callback").status_code, 303)
        page = self.client.get("/").text
        self.assertIn('name="expected_source" required', page)
        form = {
            "csrf": re.search('name="csrf" value="([^"]+)', page)[1],
            "nonce": re.search('name="nonce" value="([^"]+)', page)[1],
            "kind": "develop",
            "action": "submit",
            "body": "Vis aktive piloter",
        }
        headers = {"Origin": self.web.URL}
        self.assertNotEqual(
            self.client.post("/owner", data=form, headers=headers).status_code, 303
        )
        response = self.client.post(
            "/owner", data=form | {"expected_source": "pilots"}, headers=headers
        )
        self.assertEqual(response.status_code, 303)
        with f.database() as db:
            self.assertEqual(
                db.execute("SELECT expected_source FROM requests").fetchone()[0],
                "pilots",
            )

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
            headers = {"Origin": self.web.URL}
            post = {
                "kind": "forum",
                "action": "question",
                "channel": "Felles",
                "topic": "Test",
                "body": "</textarea>Test",
            }
            stale = self.client.post("/owner", data=post, headers=headers)
            self.assertEqual(stale.status_code, 403)
            self.assertIn("&lt;/textarea&gt;Test", stale.text)
            self.assertFalse(f.inbox("Felles"))
            saved = self.client.post(
                "/owner", data=post | {"csrf": csrf}, headers=headers
            )
            self.assertEqual(saved.status_code, 303)
            shown = self.client.get(saved.headers["location"])
            self.assertIn("<details open><summary>Test", shown.text)
            self.assertEqual(shown.headers["referrer-policy"], "same-origin")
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

    def test_provider_credentials_bind_claim_and_finish(self):
        import dispatch

        with patch.dict(os.environ, RUNNER_KEY="x" * 40, CLAUDE_RUNNER_KEY="z" * 40):

            def send(key, **data):
                return self.client.post(
                    "/runner",
                    json=data,
                    headers={"Authorization": "Bearer " + key * 40},
                )

            dispatch.request("birgerlie/CNE", "qa", provider="claude")
            self.assertEqual(
                send("x", op="claim", provider="claude", chat=True).status_code, 403
            )
            self.assertEqual(
                send("z", op="claim", provider="codex", chat=True).status_code, 403
            )
            self.assertEqual(send("x", op="claim", chat=True).json(), {})
            job = send("z", op="claim", provider="claude", chat=True).json()
            payload = {
                "op": "finish",
                "ticket": job["ticket"],
                "id": job["id"],
                "ok": True,
                "body": "test",
            }
            self.assertEqual(send("x", **payload, used="ChatGPT").status_code, 400)
            self.assertEqual(
                send("z", **payload, provider="claude", used="Claude").status_code, 200
            )
            self.assertEqual(
                send("z", **payload, provider="claude", used="Claude").status_code, 400
            )
            with patch.dict(os.environ, CLAUDE_RUNNER_KEY="x" * 40):
                self.assertEqual(send("x", op="claim").status_code, 403)

    def test_owner_previews_then_submits_automatic_choice(self):
        import dispatch
        import model_selection
        from test_model_selection import seed
        from test_models import CLAUDE, CODEX, PROJECT

        oauth = Mock()
        oauth.authorize_access_token = AsyncMock(return_value={})
        oauth.get = AsyncMock(return_value=Mock(json=Mock(return_value={"id": 42})))
        with (
            patch.dict(os.environ, RUNNER_KEY="x" * 40, CLAUDE_RUNNER_KEY="y" * 40),
            patch.object(self.web, "oauth", return_value=oauth),
            patch.object(self.web, "creds", return_value={"client_id": "synthetic"}),
        ):
            headers = {"Origin": self.web.URL}
            self.assertEqual(
                self.client.post(
                    "/owner", data={"kind": "codex", "preview": "1"}, headers=headers
                ).status_code,
                403,
            )
            self.assertEqual(self.client.get("/callback").status_code, 303)
            dispatch.claim(provider="claude", catalog=CLAUDE)
            dispatch.claim(catalog=CODEX)
            with f.database() as db:
                seed(db)
            page = self.client.get("/").text
            self.assertEqual(page.count('value="model/auto/auto"'), 2)
            self.assertIn("Forhåndsvis automatisk valg", page)
            form = {
                "csrf": re.search('name="csrf" value="([^"]+)', page)[1],
                "kind": "codex",
                "mode": "backend",
                "project": PROJECT,
                "focus": "Refaktorer regler <tag>",
                "preference": model_selection.ROUTE,
            }
            preview = form | {"preference": model_selection.PREVIEW}
            self.assertEqual(
                self.client.post(
                    "/owner", data=preview | {"csrf": ""}, headers=headers
                ).status_code,
                403,
            )
            out = self.client.post(
                "/owner", data=preview, headers=headers, follow_redirects=True
            )
            self.assertEqual(out.status_code, 200)
            self.assertIn("Astra · low", out.text)
            self.assertNotIn("<tag>", out.text)
            with f.database() as db:
                self.assertNotIn(
                    "Refaktorer regler",
                    db.execute("select data from model_preview").fetchone()[0],
                )
                db.execute("update model_preview set seen='2000-01-01'")
            self.assertNotIn("Siste forhåndsvisning", self.client.get("/").text)
            with f.database() as db:
                self.assertFalse(
                    db.execute(
                        "SELECT 1 FROM codex_jobs WHERE series IS NULL"
                    ).fetchone()
                )
            # An offline runner between preview and submission cannot receive the job.
            dispatch.claim(chat=False, provider="codex")
            self.assertEqual(
                self.client.post("/owner", data=form, headers=headers).status_code, 303
            )
            job = dispatch.claim(provider="claude", catalog=CLAUDE)
            self.assertEqual(job["provider"], "claude")
            self.assertTrue(job["model"])
            self.assertNotIn("reason", job)
            dispatch.claim(chat=False, provider="claude")
            unavailable = self.client.post(
                "/owner", data=form, headers=headers, follow_redirects=True
            )
            self.assertIn("Modell utilgjengelig", unavailable.text)

    def test_only_owner_feedback_can_change_the_next_project_preview(self):
        import dispatch
        from test_model_learning import example
        from test_models import CLAUDE, CODEX, PROJECT

        oauth = Mock()
        oauth.authorize_access_token = AsyncMock(return_value={})
        oauth.get = AsyncMock(return_value=Mock(json=Mock(return_value={"id": 42})))
        with (
            patch.dict(os.environ, RUNNER_KEY="x" * 40, CLAUDE_RUNNER_KEY="y" * 40),
            patch.object(self.web, "oauth", return_value=oauth),
            patch.object(self.web, "creds", return_value={"client_id": "synthetic"}),
        ):
            headers = {"Origin": self.web.URL}
            dispatch.claim(provider="claude", catalog=CLAUDE)
            dispatch.claim(catalog=CODEX)
            with f.database() as db:
                for i in range(3):
                    example(db, i, 5 if i else None, focus="Refaktorer <test>")
                # Leave the first job accessible after it drops out of the queue panel.
                for i in range(8):
                    example(db, 20 + i, None, role="qa")
            form = {
                "kind": "codex",
                "mode": "backend",
                "project": PROJECT,
                "preference": "rate/1/5",
            }
            self.assertEqual(
                self.client.post("/owner", data=form, headers=headers).status_code, 403
            )
            self.assertNotIn("model-learning", self.client.get("/").text)
            self.assertEqual(self.client.get("/callback").status_code, 303)
            page = self.client.get("/").text
            self.assertIn('id="model-learning"', page)
            self.assertIn('value="rate/1/5"', page)
            self.assertIn("Refaktorer &lt;test&gt;", page)
            self.assertNotIn("<private>", page)
            self.assertIn("Samler data · 2/3", page)
            self.assertEqual(
                self.client.post("/owner", data=form, headers=headers).status_code, 403
            )
            form["csrf"] = re.search('name="csrf" value="([^"]+)', page)[1]
            self.assertEqual(
                self.client.post(
                    "/owner", data=form, headers={"Origin": "https://other.example"}
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post("/owner", data=form, headers=headers).status_code, 303
            )
            preview = form | {
                "preference": "model/preview/auto",
                "focus": "Refaktorer kode",
            }
            html = self.client.post(
                "/owner", data=preview, headers=headers, follow_redirects=True
            ).text
            self.assertIn("3/3 nyttige", html)
            self.assertIn("Fjern vurdering", html)
            clear = form | {"preference": "rate/1/clear"}
            html = self.client.post(
                "/owner", data=clear, headers=headers, follow_redirects=True
            ).text
            self.assertIn("Samler data · 2/3", html)
            self.assertNotIn('id="selection-preview"', html)
            with f.database() as db:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM codex_jobs").fetchone()[0], 11
                )

    def test_model_comparison_isolates_replies(self):
        from runner import worker
        from test_models import CLAUDE, CODEX, PROJECT

        oauth = Mock()
        oauth.authorize_access_token = AsyncMock(return_value={})
        oauth.get = AsyncMock(return_value=Mock(json=Mock(return_value={"id": 42})))
        with (
            patch.dict(os.environ, RUNNER_KEY="x" * 40, CLAUDE_RUNNER_KEY="y" * 40),
            patch.object(self.web, "oauth", return_value=oauth),
            patch.object(self.web, "creds", return_value={"client_id": "synthetic"}),
        ):
            self.assertEqual(self.client.get("/callback").status_code, 303)

            def send(provider, **payload):
                key = "x" if provider == "codex" else "y"
                reply = self.client.post(
                    "/runner",
                    json={"provider": provider, **payload},
                    headers={"Authorization": "Bearer " + key * 40},
                )
                self.assertEqual(reply.status_code, 200)
                return reply.json()

            for provider, catalog in [("claude", CLAUDE), ("codex", CODEX)]:
                self.assertFalse(send(provider, op="claim", chat=True, models=catalog))
            page = self.client.get("/").text
            self.assertIn("model/compare/medium", page)
            form = {
                "csrf": re.search('name="csrf" value="([^"]+)', page)[1],
                "kind": "codex",
                "project": PROJECT,
                "mode": "qa",
                "focus": "synthetic",
                "preference": "model/compare/medium",
            }
            self.assertEqual(
                self.client.post(
                    "/owner", data=form, headers={"Origin": self.web.URL}
                ).status_code,
                303,
            )
            prompts = []
            for provider, catalog in [
                ("claude", CLAUDE),
                ("codex", CODEX),
                ("claude", CLAUDE),
            ]:
                job = send(provider, op="claim", chat=True, models=catalog)
                self.assertEqual(
                    job["context"], {"project": PROJECT, "focus": "synthetic"}
                )
                prompts.append(worker.build_prompt(job))
                version = worker.models.MODELS[job["model"]][1]
                m = worker.models.report(
                    prompts[-1],
                    version,
                    "reported",
                    {"input_tokens": 100, "output_tokens": 20},
                )
                send(
                    provider,
                    op="finish",
                    ticket=job["ticket"],
                    id=job["id"],
                    body="secret earlier answer",
                    ok=True,
                    used="Claude" if provider == "claude" else "ChatGPT",
                    metrics=m,
                )
            self.assertEqual(len(set(prompts)), 1)
            self.assertNotIn("secret earlier answer", prompts[-1])
            self.assertIn("Identisk oppgavetekst", self.client.get("/").text)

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

    def test_feedback_page(self):
        import learning

        self.assertEqual(self.client.get("/learn").status_code, 403)
        page = learning.page("dont-share", "https://testserver")
        link = re.search(r'href="https://testserver(/f/[^"]+)', page)[1]
        form = self.client.get(link)
        self.assertEqual(form.status_code, 200)
        self.assertNotIn("dont-share", form.text)
        nonce = re.search('name="nonce" value="([^"]+)', form.text)[1]
        data = {
            "task": "Finne riktig ressurs",
            "answer": "help",
            "hurdle": "slow",
            "nonce": nonce,
        }
        result = self.client.post(link, data=data)
        self.assertEqual(result.status_code, 200)
        receipt = re.search('href="(/receipt/[^"]+)', result.text)[1]
        self.assertIn("mottatt", self.client.get(receipt).text)
        learning.change(
            {
                "project": "birgerlie/BrandInUse",
                "step": "reply",
                "task": data["task"],
                "status": "testing",
            }
        )
        status = self.client.get(receipt).text
        self.assertIn("liten gruppe", status)
        self.assertNotIn(nonce, status)
        self.assertEqual(
            self.client.post(link, data={**data, "answer": "bad"}).status_code, 400
        )

    def test_live_voice(self):
        import voice

        self.assertEqual(len(set(voice.VOICES.values())), 21)
        self.assertEqual(self.client.post("/voice").status_code, 403)
        from types import SimpleNamespace

        request = SimpleNamespace(
            headers={"origin": self.web.URL, "x-csrf": "token"},
            session={"owner": "42", "csrf": "token"},
        )
        import asyncio

        event = f.post("Felles", "codex-qa", "all", "topic", "note", "Et spørsmål.")

        async def stream():
            yield json.dumps({"id": event, "sdp": "v=0\r\nm=audio 9 UDP"}).encode()

        request.stream = stream
        with (
            patch.dict(os.environ, OPENAI_VOICE_API_KEY="mock"),
            patch.object(
                voice.httpx.AsyncClient, "post", new_callable=AsyncMock
            ) as post,
        ):
            post.return_value = Mock(status_code=201)
            post.return_value.json.return_value = {"transport": {"sdp": "answer"}}
            res = asyncio.run(voice.play(request))
            self.assertEqual(res.status_code, 200)
            session = post.call_args.kwargs["json"]["session"]
            self.assertEqual(session["model"], "gpt-live-1.1")
            self.assertEqual(session["audio"]["output"]["voice"], voice.VOICES["qa"])
            self.assertNotIn(b"mock", res.body)

    def test_stranger_cannot_close_a_task(self):
        import board

        e = f.post("Felles", "qa", "all", "standup", "standup", "Mål")
        board.update(
            {"event": e, "role": "qa", "action": "assign", "body": "Viktig jobb"}
        )
        before = f.inbox("Felles")
        data = {
            "event": e,
            "role": "qa",
            "action": "complete",
            "kind": "followup",
            "revision": 1,
            "csrf": "fake",
        }
        self.assertEqual(
            self.client.post(
                "/owner", data=data, headers={"Origin": self.web.URL}
            ).status_code,
            403,
        )
        self.assertEqual(before, f.inbox("Felles"))
        self.assertIn("Viktig jobb", board.pending())
