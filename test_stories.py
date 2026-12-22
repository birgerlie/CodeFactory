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
import pilotgate
import requestflow as flow
import stories
import teams

P = "birgerlie/BrandInUse"
URL = "https://testserver"

READY = {
    "why_product": "Folk skal stole på materiellet",
    "criteria": "1. Logoen tilhører kunden\n- Brukeren kan bytte",
}


class Stories(unittest.TestCase):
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
                FACTORY_URL=URL,
                CF_FEEDBACK_KEY_BRANDINUSE="a" * 32,
                CF_BUILD_KEY_BRANDINUSE="b" * 32,
                CF_FEEDBACK_KEY_CNE="c" * 32,
            )
        )
        self.c = self.enterContext(
            TestClient(
                Starlette(
                    routes=[
                        *stories.routes,
                        *pilotgate.routes,
                        Route("/pilot/ready", flow.ready, methods=["POST"]),
                    ]
                ),
                base_url=URL,
            )
        )
        self.headers = {"Authorization": "Bearer " + "a" * 32}

    def api(self, op, user="anna", code=200, headers=None, **kw):
        r = self.c.post(
            "/story/api",
            json={"project": P, "op": op, "user_ref": user, **kw},
            headers=headers or self.headers,
        )
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def start(self, user="anna", **kw):
        return self.api(
            "start",
            user,
            **{"feature": "Velg logo", "cohort_ref": "nord.editor", "asked": "user"}
            | kw,
        )

    def tell(self, user="anna", why="Feil logo har gått ut til kunde"):
        t = self.start(user)["story"]
        self.api("say", user, story=t, text="Riktig logo valgt for hver kunde")
        self.api("say", user, story=t, text="Velger logo manuelt")
        v = self.api(
            "say", user, story=t, **({"text": why} if why else {"unknown": True})
        )
        self.assertEqual(v["step"], "confirm")
        self.assertEqual(self.api("confirm", user, story=t, right=True)["step"], "sent")
        return t

    def owner(self, action, i=1, **kw):
        flow.change({"id": str(i), "action": action, **kw})

    def stage(self, i=1):
        with f.database() as db:
            return flow.get(db, i)["stage"]

    def deliver(self, code=200, **kw):
        r = self.c.post(
            "/pilot/ready",
            json={
                "project": P,
                "feature": "Velg logo",
                "request_id": 1,
                "version": "1" * 40,
                **dict.fromkeys(("ci", "review", "isolated", "rollback"), True),
                "solution": "Vi viser hvilken kunde logoen tilhører",
                "pr": f"https://github.com/{P}/pull/60",
                "proof": ["test eier", "test bytte"],
            }
            | kw,
            headers={"Authorization": "Bearer " + "b" * 32},
        )
        self.assertEqual(r.status_code, code)

    def pilot(self, op, user="anna", **kw):
        return self.c.post(
            "/pilot/" + op,
            json={
                "project": P,
                "feature": "Velg logo",
                "cohort_ref": "nord.editor",
                "user_ref": user,
                "version": "1" * 40,
                "attempt": 1,
            }
            | kw,
            headers=self.headers,
        ).json()

    def test_whole_loop_for_one_user(self):
        t = self.tell()
        self.assertEqual(self.stage(), "waiting")
        self.owner("build", **READY)
        self.assertEqual(self.stage(), "build")
        active = teams.work("git@github.com:birgerlie/brandinuse.git")["build"][0]
        self.assertEqual(active["criteria"][0], "Logoen tilhører kunden")
        why = f.graph(P, active["task"], mode="why")
        self.assertIn(
            "reason:Feil logo har gått ut til kunde", [e["object"] for e in why]
        )
        self.deliver(400, proof=["bare en"])
        self.deliver(400, pr="https://github.com/other/repo/pull/1")
        self.assertEqual(self.stage(), "build")
        self.deliver()
        self.assertFalse(self.pilot("check", "ben")["enabled"])
        self.assertTrue(self.pilot("check")["enabled"])
        self.assertIn("hvilken kunde", self.api("read", story=t)["solution"])
        self.api("rate", code=400, story=t, outcome="better")
        self.assertTrue(self.pilot("used")["accepted"])
        self.assertTrue(self.api("read", story=t)["ask_outcome"])
        self.api("rate", story=t, outcome="better")
        self.assertEqual(self.stage(), "peers")
        with self.assertRaises(ValueError):
            self.owner("release", version="2" * 40, message="Nytt")
        with self.assertRaises(ValueError):
            self.owner("release", version="1" * 40)
        self.owner("release", version="1" * 40, message="Logoen viser nå kunde")
        self.assertTrue(self.pilot("check", "ben")["enabled"])
        self.assertEqual(self.api("read", story=t)["answer"], "Logoen viser nå kunde")

    def test_no_build_without_confirmed_why(self):
        t = self.tell(why=None)
        with self.assertRaisesRegex(ValueError, "hvorfor fra brukeren"):
            self.owner("build", **READY)
        with self.assertRaises(ValueError):
            self.owner("clarify")
        self.owner("clarify", message="Hva skjedde sist det ble feil?")
        v = self.api("read", story=t)
        self.assertEqual(
            (v["step"], v["question"]), ("why", "Hva skjedde sist det ble feil?")
        )
        with self.assertRaises(ValueError):
            self.owner("build", **READY)
        self.api("say", story=t, text="Kunden klaget")
        self.api("confirm", story=t, right=True)
        self.assertEqual(self.stage(), "ask")
        self.owner("build", **READY)
        self.assertEqual(self.stage(), "build")

    def test_needs_product_why_and_criteria(self):
        self.tell()
        for bad in (
            {"why_product": ""},
            {"criteria": "Bare ett"},
            {"criteria": "\n".join("abcdef")},
            {"criteria": "Likt\nLikt"},
        ):
            with self.assertRaises(ValueError):
                self.owner("build", **READY | bad)
        self.assertEqual(self.stage(), "waiting")

    def test_roles_advise_and_owner_decides(self):
        with f.database() as db:
            dispatch.init(db)
            db.execute("UPDATE switches SET enabled=1")
        self.tell()
        for _ in range(3):
            j = dispatch.claim()
            self.assertIn("Hvorfor for brukeren", flow.context(j)["feature_review"])
            dispatch.finish(
                j["id"],
                j["ticket"],
                json.dumps(
                    {
                        "decision": "build",
                        "risk": "low",
                        "reason": "R",
                        "acceptance": "A",
                    }
                ),
                True,
            )
        self.assertEqual(self.stage(), "ask")

    def test_no_needs_an_answer(self):
        t = self.tell()
        with self.assertRaises(ValueError):
            self.owner("reject")
        self.assertEqual(self.stage(), "waiting")
        self.owner("reject", message="Vi prioriterer eksport først")
        self.assertEqual(
            self.api("read", story=t)["answer"], "Vi prioriterer eksport først"
        )

    def test_access(self):
        t = self.tell()
        self.api("read", "ben", 400, story=t)
        self.api(
            "read", code=403, headers={"Authorization": "Bearer " + "c" * 32}, story=t
        )
        self.api("start", code=400, feature="<b>", asked="user")
        self.assertEqual(
            self.c.post(f"/story/{t}", data={"op": "say"}).status_code, 403
        )
        self.assertEqual(self.c.get("/story/" + "x" * 43).status_code, 404)

    def test_product_asks_once_a_week_and_user_always(self):
        ask = {"asked": "product", "event_id": "save-1"}
        self.assertTrue(self.start(**ask)["story"])
        self.assertIsNone(self.start(**ask)["story"])
        self.assertIsNone(self.start(**ask | {"event_id": "save-2"})["story"])
        self.assertTrue(self.start()["story"])
        self.api("start", code=400, feature="Velg logo", asked="product")

    def test_known_answers_are_public_only(self):
        self.tell()
        t = self.start("ben")["story"]
        v = self.api("say", "ben", story=t, text="Riktig logo valgt for hver kunde")
        self.assertEqual(v["known"], [])
        with f.database() as db:
            db.execute("UPDATE requests SET stage='all'")
            db.execute(
                "UPDATE stories SET answer='Riktig logo følger nå kunden' WHERE id=1"
            )
        v = self.api("read", "ben", story=t)
        self.assertEqual(v["known"], ["Riktig logo følger nå kunden"])

    def test_hosted_page(self):
        t = self.start()["story"]
        h = {"Origin": URL}
        send = lambda **d: self.c.post(f"/story/{t}", data=d, headers=h)
        self.assertIn("bedre eller smartere", self.c.get(f"/story/{t}").text)
        self.assertEqual(send(op="say", step="want", text=" ").status_code, 400)
        first = {"op": "say", "step": "want", "text": "<script> a@b.no"}
        self.assertIn("Hvordan gjør du det i dag", send(**first).text)
        self.assertIn("Hvordan gjør du det i dag", send(**first).text)
        self.assertIn(
            "Hva skjer når", send(op="say", step="today", unknown="1", text="").text
        )
        page = send(op="say", step="why", text="Tar tid").text
        self.assertIn("&lt;script&gt; [skjult]", page)
        self.assertNotIn("<script>", page)
        self.assertIn(
            "bedre eller smartere", send(op="confirm", step="confirm", right="0").text
        )
        send(**first)
        send(op="say", step="today", text="Manuelt")
        send(op="say", step="why", text="Tar tid")
        self.assertIn("Mottatt", send(op="confirm", step="confirm", right="1").text)
        again = self.c.post(
            f"/story/{t}",
            data={"op": "rate", "step": "sent", "outcome": "better"},
            headers=h,
            follow_redirects=False,
        )
        self.assertEqual(again.status_code, 303)
        send(op="confirm", step="confirm", right="1")
        self.assertEqual(len(stories.story(P)), 1)
        self.assertNotIn("<script>", flow.page("token"))
        self.assertIn('form="act-1"', flow.page("token"))

    def test_work_resolves_repo(self):
        for ok in (
            P,
            "https://github.com/birgerlie/BrandInUse.git",
            "ssh://git@github.com/birgerlie/brandinuse",
            "https://token@github.com/birgerlie/brandinuse/",
        ):
            self.assertEqual(teams.work(ok)["project"], P)
        for bad in ("birgerlie/ukjent", "https://evil.test/birgerlie/BrandInUse", ""):
            self.assertFalse(teams.work(bad)["known"])


if __name__ == "__main__":
    unittest.main()
