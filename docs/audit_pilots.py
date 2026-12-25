"""Read-only audit of the pilot contract using isolated synthetic test data.

Run from the repo root with uv run --locked python -m docs.audit_pilots.
Reports observations without asserting that today's gaps should be preserved.
"""

import json

import autodev
import viewspec
from test_autodev import SOURCE, Automation


def inspect_candidate(source):
    case = Automation("test_closed_loop")
    try:
        case.setUp()
        db = case.db
        db.execute(
            "UPDATE requests SET body=? WHERE id=?",
            ("Vis aktive piloter. " * 30, case.id),
        )
        votes = {
            role: json.dumps(
                {
                    "decision": "build",
                    "risk": "low",
                    "reason": "Grunn " * 33,
                    "acceptance": "Bare piloter " + role,
                }
            )
            for role in autodev.ROLES
        }
        autodev.update(db, case.auth | {"op": "votes", "votes": votes})
        task = db.execute("SELECT body FROM events WHERE kind='task'").fetchone()
        criteria = json.loads(task["body"])["acceptance_criteria"]
        brief = " ".join(c["text"] for c in criteria)
        missing = [role for role in votes if "Bare piloter " + role not in brief]
        print(f"{source}: {len(brief)} tegn, utelatte kriterier {missing}")
        xml = SOURCE.replace('"pilots"', f'"{source}"').replace(
            "Forsøk", "Aktive piloter"
        )
        candidate = {
            "op": "candidate",
            "source": xml,
            "base": case.job["base"],
            "sha": case.claims["sha"],
            "review": {"approve": True, "reason": "Simulert godkjenning"},
        }
        try:
            autodev.update(db, case.auth | candidate)
        except ValueError:
            if (
                source == "pilots"
                or db.execute("SELECT 1 FROM pilot_trials").fetchone()
            ):
                raise
            print("Feil datakilde avvist før CI, ingen pilot opprettet")
            return
        autodev.activate(db, case.claims, xml)
        autodev.activate(db, case.claims, xml)
        actual = viewspec.validate(autodev.live(db)["source"])
        count = db.execute("SELECT count(*) FROM pilot_trials").fetchone()[0]
        print(f"Forventet pilots, aktiv kilde {actual}, antall forsøk {count}")
    finally:
        case.doCleanups()


if __name__ == "__main__":
    for data_source in ("pilots", "ci"):
        inspect_candidate(data_source)
