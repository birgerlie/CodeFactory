import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import factory as f
import overview


class Tests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        old = f.HOME
        self.addCleanup(setattr, f, "HOME", old)
        f.HOME = Path(d.name)
        self.g = f.goal(
            "p",
            "codex",
            "Speed",
            "Buyer",
            "Less time",
            "Avoid retries",
            "seconds",
            "brief",
        )
        self.t = f.task(
            "p", "codex", self.g, "claude", "Retry", "avoid loss", "one order"
        )

    def test_handoff(self):
        i = f.post("p", "codex", "claude", "work", "handoff", "test", "task:2")
        self.assertEqual(f.inbox("p", "claude", i - 1)[0]["body"], "test")
        self.assertEqual(f.inbox("p", "birger", i - 1), [])
        self.assertEqual(len(f.thread("p", "work")), 1)
        self.assertEqual(
            {x["relation"] for x in f.graph("p", self.t, mode="why")},
            {"contributesTo", "assignedTo", "improves", "measuredBy", "serves"},
        )

    def test_boundary(self):
        for a, k in [("codex", "decision"), ("birger", "note")]:
            with self.assertRaises(ValueError):
                f.post("p", a, "all", "t", k, "yes")
        with self.assertRaises(ValueError):
            f.task("other", "claude", self.g, "codex", "a", "b", "c")
        with self.assertRaises(ValueError):
            f.relate("p", "claude", "decision:1", "rulesOn", self.t, "x", "x")
        self.assertEqual(f.inbox("other"), [])

    def test_dissent(self):
        i = f.post("p", "claude", "codex", "d", "dissent", "<b>risk</b>", self.t)
        f.post("p", "codex", "all", "d", "proposal", "go ahead")
        self.assertEqual(len(f.graph("p", mode="dissent")), 1)
        self.assertIn("&lt;b&gt;risk", overview.page())
        node = f"dissent:{i}"
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value=node),
            patch("builtins.print"),
        ):
            f.decide("p", node, "wait")
        self.assertEqual(f.graph("p", mode="dissent"), [])
        self.assertEqual(len(f.thread("p", "d")), 2)

    def test_feedback(self):
        fixture = b'[[{"id":3,"title":"problem","html_url":"https://example.org"}]]'
        with patch("subprocess.check_output", return_value=fixture):
            self.assertEqual(f.sync("a/b", "p")["imported"], 3)
            self.assertEqual(f.sync("a/b", "p")["imported"], 0)
        self.assertEqual(len(f.graph("p", mode="gaps")), 1)
        f.relate("p", "qa", "test:a", "tests", self.t, "repo", "ok")
        self.assertEqual(len(f.graph("p", mode="gaps")), 1)
        metric = f.graph("p", mode="gaps")[0]["object"]
        f.relate(
            "p", "qa", "evidence:pilot", "contradicts", metric, "observations", "slow"
        )
        self.assertFalse(f.graph("p", mode="gaps"))
        self.assertIn("@graph", f.export("p"))

    def test_catalog(self):
        self.assertEqual(f.catalog("send kvittering")[0]["id"], "mail")
        f.relate("p", "codex", self.t, "uses", "service:rooms", "repo", "duel")
        with self.assertRaises(ValueError):
            f.relate("p", "codex", self.t, "uses", "service:no", "repo", "duel")

    def test_library(self):
        for p in f.ROOT.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", p.read_text()):
                self.assertTrue((p.parent / link).is_file(), link)
        with self.assertRaises(KeyError):
            f.library("../../factory.py")


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_two_clients(self):
        import sys
        from contextlib import AsyncExitStack

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as d:
            async with AsyncExitStack() as stack:

                async def connect():
                    cfg = StdioServerParameters(
                        command=sys.executable,
                        args=[str(Path(f.__file__).resolve()), "serve"],
                        env={"FACTORY_HOME": d},
                        cwd=d,
                    )
                    a, b = await stack.enter_async_context(stdio_client(cfg))
                    c = await stack.enter_async_context(ClientSession(a, b))
                    await c.initialize()
                    return c

                one, two = await connect(), await connect()
                self.assertNotIn(
                    "decide", [t.name for t in (await one.list_tools()).tools]
                )
                sent = await one.call_tool(
                    "post",
                    {
                        "project": "demo",
                        "actor": "codex",
                        "recipient": "claude",
                        "topic": "handover",
                        "kind": "question",
                        "body": "Check PR 17",
                    },
                )
                self.assertFalse(sent.isError)
                got = await two.call_tool(
                    "inbox", {"project": "demo", "recipient": "claude"}
                )
                self.assertIn("Check PR 17", got.content[0].text)
                reply = await two.call_tool(
                    "post",
                    {
                        "project": "demo",
                        "actor": "claude",
                        "recipient": "codex",
                        "topic": "handover",
                        "kind": "note",
                        "body": "Received",
                    },
                )
                self.assertFalse(reply.isError)
                self.assertIn(
                    "Received",
                    (
                        await one.call_tool(
                            "inbox", {"project": "demo", "recipient": "codex"}
                        )
                    )
                    .content[0]
                    .text,
                )
                self.assertTrue(
                    (await two.get_prompt("factory", {"workflow": "retro"})).messages
                )


class Workflow(unittest.TestCase):
    def test_value_review(self):
        from workers import assess

        with tempfile.TemporaryDirectory() as d, patch.object(f, "HOME", Path(d)):
            g = f.goal(
                "project",
                "codex",
                "Join",
                "friends",
                "Finish",
                "Fun",
                "completion",
                "brief",
            )
            t = f.task("project", "claude", g, "codex", "Join", "Easy", "2 players")
            f.post("project", "claude", "codex", "review", "dissent", "unverified", t)
            result = assess("project", t, "standup")
            self.assertIn("dissent:", result["summary"])
            self.assertEqual(f.thread("project", t)[-1]["actor"], "facilitator")
            self.assertEqual(f.graph("project", mode="dissent")[0]["object"], t)
