"""Repeatable technical BML 01 benchmark. Always uses an isolated database."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import board
import dispatch
import factory as f
import overview
import teams


def run_cases():
    totals = {
        "visible": 0,
        "false_receipts": 0,
        "true_receipts": 0,
        "failed_receipts": 0,
        "closed_visible": 0,
    }
    channels = ["Felles", *teams.TEAMS]
    for channel in channels:
        project = channel if channel != "Felles" else "birgerlie/CodeFactory"
        for case in ["on_time", "late", "changed", "identical", "failed"]:
            with (
                tempfile.TemporaryDirectory() as root,
                patch.object(f, "HOME", Path(root)),
            ):
                e = f.post(channel, "qa", "all", "Standup", "standup", "Dagens mål")
                form = {
                    "event": e,
                    "role": "qa",
                    "action": "assign",
                    "body": "Unik prøvehandling",
                }
                if case != "late":
                    board.update(form)
                dispatch.request(project, "qa")
                job = dispatch.claim()
                context = board.context(job)
                expected = [] if case == "late" else [form["body"]]
                if not any(
                    r["id"] == e
                    and r["followup"] == expected
                    and r["body"] == "Dagens mål"
                    for r in context
                ):
                    raise AssertionError("Feil innhold i rollekontekst")
                if case in ("changed", "late", "identical"):
                    board.update(
                        {
                            **form,
                            "body": "Endret prøvehandling"
                            if case == "changed"
                            else form["body"],
                        }
                    )
                dispatch.finish(job["id"], job["ticket"], "Svar", case != "failed")
                row = board.board(project)[0]["steps"][0]
                ack = bool(row["received"])
                if case == "on_time":
                    totals["true_receipts"] += int(ack)
                    f.post(channel, "qa", "all", "Ny standup", "standup", "Nytt mål")
                    totals["visible"] += int(
                        "Unik prøvehandling"
                        in overview.page()
                        .split("Aktivitet og overleveringer")[0]
                        .split("Prioritert fra GitHub")[0]
                        .split("Ingen åpne innvendinger")[0]
                    )
                    board.update(
                        {
                            **form,
                            "action": "complete",
                            "revision": str(row.get("revision", 0)),
                        }
                    )
                    totals["closed_visible"] += int(
                        "Unik prøvehandling"
                        in overview.page().split("Ingen åpne innvendinger")[0]
                    )
                elif case == "failed":
                    totals["failed_receipts"] += int(ack)
                else:
                    totals["false_receipts"] += int(ack)
    return totals


class SafetyTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(f, "HOME", Path(root)))
        self.e = f.post("Felles", "qa", "all", "start", "standup", "Oppfølging")
        self.form = {"event": self.e, "action": "assign", "role": "qa", "body": "Før"}

    def test_board_role_names_and_scope(self):
        from html import escape

        screen = board.render("test")
        self.assertEqual(len(dispatch.MODES), 21)
        for role, label in dispatch.MODES.items():
            self.assertIn(f'<option value="{role}">{escape(label)}</option>', screen)
        for project, config in teams.TEAMS.items():
            self.assertEqual(board.board(project)[0]["id"], self.e)
            self.assertTrue(set(config["roles"]).issubset(dispatch.MODES))
        with self.assertRaises(ValueError):
            board.update({**self.form, "role": "unknown"})
        with self.assertRaises(ValueError):
            board.board("unknown/project")

    def test_all_roles_after_new_standup(self):
        for role in dispatch.MODES:
            board.update({**self.form, "role": role, "body": f"Kontroll-{role}-1"})
        f.post("Felles", "qa", "all", "neste", "standup", "Neste")
        panel = board.pending()
        for i, role in enumerate(dispatch.MODES):
            self.assertIn(f"Kontroll-{role}-1", panel)
            ctx = board.context({"id": i + 1, "mode": role, "project": "birgerlie/CNE"})
            self.assertEqual(
                [s for item in ctx for s in item["followup"]], [f"Kontroll-{role}-1"]
            )
        with f.database() as db:
            board.received(db, 1)
        received = [s["role"] for s in board.board()[-1]["steps"] if s["received"]]
        self.assertEqual(received, [next(iter(dispatch.MODES))])

    def test_old_forms_do_not_close_new_work(self):
        board.update(self.form)
        board.update({**self.form, "body": "Neste"})
        with self.assertRaises(ValueError):
            board.update({**self.form, "action": "complete", "revision": 1})
        self.assertIn("Neste", board.pending())

    def test_upgrade_and_previous_writer(self):
        with f.database() as db:
            db.execute(
                "CREATE TABLE followup(event INTEGER,role TEXT,received TEXT,detail TEXT,completed TEXT,PRIMARY KEY(event,role))"
            )
            db.execute(
                "CREATE TABLE delivered(job INTEGER,event INTEGER,role TEXT,PRIMARY KEY(job,event,role))"
            )
            db.execute(
                "INSERT INTO followup(event,role,detail) VALUES(?, 'qa','In flight')",
                (self.e,),
            )
            db.execute("INSERT INTO delivered VALUES(1,?,'qa')", (self.e,))
        with f.database() as db:
            board.received(db, 1)
            self.assertIsNone(db.execute("SELECT received FROM followup").fetchone()[0])
            db.execute("INSERT INTO delivered VALUES(2,?,'qa')", (self.e,))
            self.assertEqual(
                db.execute("SELECT detail FROM followup").fetchone()[0], "In flight"
            )

    def test_long_handoff(self):
        for j in range(15):
            e = f.post("Felles", "qa", "all", "log", "standup", "x" * 1300)
            board.update({**self.form, "event": e})
        ctx = board.context({"id": 42, "mode": "qa", "project": "birgerlie/CNE"})
        with f.database() as db:
            board.received(db, 42)
        self.assertLess(len(ctx), 15)
        self.assertEqual(
            {r["id"] for r in ctx},
            {r["id"] for r in board.board() if any(s["received"] for s in r["steps"])},
        )


class CycleTest(unittest.TestCase):
    def test_followup_contract(self):
        self.assertEqual(
            run_cases(),
            {
                "visible": 6,
                "false_receipts": 0,
                "true_receipts": 6,
                "failed_receipts": 0,
                "closed_visible": 0,
            },
        )


if __name__ == "__main__":
    print(json.dumps(run_cases()))
