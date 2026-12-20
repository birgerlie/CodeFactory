import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import board
import discovery
import factory as f
import learning as l


class Cycle(TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(f, "HOME", Path(folder)))
        self.p = "birgerlie/BrandInUse"
        self.t = l.TRACKS[self.p][1][1]
        self.i = l.create(
            self.p, self.t, "hypotese", "v1", 10, 3, "#33", "Flere avbrudd"
        )

    def token(self, phase):
        with f.database() as db:
            return db.execute(
                "SELECT " + phase + "_token FROM cycles WHERE id=?", (self.i,)
            ).fetchone()[0]

    def submit(self, token, responses):
        for response in responses:
            l.record(token, self.t, response, "none", uuid4().hex)

    def test_cutover(self):
        b = self.token("baseline")
        self.submit(b, ["solo", "help"])
        with self.assertRaises(ValueError):
            l.advance(self.p, self.i, "pilot", "v2")
        self.submit(b, ["blocked"])
        l.advance(self.p, self.i, "pilot", "v2")
        a = self.token("pilot")
        self.assertNotEqual(a, b)
        with self.assertRaises(ValueError):
            self.submit(b, ["solo"])
        with self.assertRaises(ValueError):
            l.advance(self.p, self.i, "learn", "too soon", "ship", "test")
        self.submit(a, ["solo", "solo", "help"])
        stats = l.learning(self.p)["cycles"][0]["results"]
        self.assertAlmostEqual(stats["delta"], 100 / 3)
        self.assertIn("Mål nådd", stats["signal"])
        self.assertIn("pilot", l.page("x", "https://test"))
        self.assertNotIn(a, str(l.learning(self.p)))
        l.advance(self.p, self.i, "learn", "improved", "extend", "Check again")
        with self.assertRaises(ValueError):
            self.submit(a, ["help"])
        self.assertIn("improved", board.board(self.p)[0]["body"])
        self.assertEqual(sum(x["relation"] == "informs" for x in f.graph(self.p)), 6)

    def test_negative_guard(self):
        self.submit(self.token("baseline"), ["help"] * 3)
        l.advance(self.p, self.i, "pilot", "v2")
        self.submit(self.token("pilot"), ["solo", "solo", "blocked"])
        with self.assertRaises(ValueError):
            l.advance(self.p, self.i, "learn", "ignore", "ship", "today")
        self.assertIn("Stopp", l.learning(self.p)["cycles"][0]["results"]["signal"])

    def test_isolation(self):
        discovery.capture(self.p, "simulation", "Fake result")
        with f.database() as db:
            channels = dict(db.execute("SELECT project,token FROM channels"))
        self.assertEqual(len(set(channels.values())), 5)
        for p, token in channels.items():
            n = uuid4().hex
            for _ in range(2):
                l.record(token, l.TRACKS[p][1][0], "help", "unclear", n)
            self.assertEqual(l.learning(p)["signals_30d"][0]["responses"], 1)
        self.assertEqual(l.learning(self.p)["cycles"][0]["results"]["baseline"]["n"], 0)
        l.change({"project": self.p, "step": "rotate"})
        with self.assertRaises(ValueError):
            self.submit(channels[self.p], ["solo"])
