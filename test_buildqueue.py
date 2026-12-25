import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import buildqueue as b
import factory as f
import forum
from teams import TEAMS


class TestBuildQueue(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(f, "HOME", Path(temp)))
        self.repo = "birgerlie/CNE"

    def queue(self, db, i=1, project=None):
        return b.enqueue(
            db, i, project or self.repo, "Samtale", "Bruk syntetisk katalog"
        )

    def test_routes_and_graph(self):
        for i, project in enumerate(TEAMS, 1):
            with f.database() as db:
                task = self.queue(db, i, project)
                self.assertEqual(task, self.queue(db, i, project))
            jobs = b.build_queue(project)
            roles = set(TEAMS[project]["roles"]) | {
                "qa",
                "review",
                "release",
                "completion",
            }
            self.assertEqual({j["role"] for j in jobs}, roles)
            self.assertEqual(len(jobs), len(roles))
            self.assertEqual(len({j["topic"] for j in jobs}), 1)
            self.assertEqual(len(forum.forum(project, jobs[0]["topic"])), len(roles))
            self.assertEqual(len(b.build_queue(project, "qa")), 1)
            self.assertEqual(
                {
                    r["object"]
                    for r in f.graph(project, task, mode="why")
                    if r["relation"] == "assignedTo"
                },
                {"agent:" + k for k in roles},
            )
            for job in jobs:
                self.assertEqual(job["task_id"], task)
                self.assertIn(
                    job["event_id"], [r["id"] for r in f.inbox(project, job["role"])]
                )
                self.assertNotIn("user_key", job)
                self.assertIn("fullmakt", job["body"])

    def test_oversized_criteria_survive_replay(self):
        criteria = [
            {"id": f"assessment:{i}", "role": role, "text": role * 800}
            for i, role in enumerate(("research", "feedback", "product"))
        ]
        with f.database() as db:
            task = b.enqueue(db, 1, self.repo, "Test", "Kort", criteria=criteria)
            self.assertEqual(self.queue(db), task)
        for job in b.build_queue(self.repo):
            self.assertEqual(job["acceptance_criteria"], criteria)
            self.assertIn("build_queue", job["body"])

    def test_old_assignment_is_preserved(self):
        with f.database() as db:
            task = self.queue(db)
            db.execute("ALTER TABLE build_assignments DROP COLUMN criteria")
        job = b.build_queue(self.repo)[0]
        self.assertEqual(job["task_id"], task)
        self.assertEqual(job["acceptance_criteria"], [])

    def test_transaction(self):
        with self.assertRaises(RuntimeError), f.database() as db:
            self.queue(db)
            b.init(db)
            raise RuntimeError()
        self.assertFalse(b.build_queue(self.repo))
        self.assertFalse(f.inbox(self.repo))

    def test_completion(self):
        with f.database() as db:
            task = self.queue(db)
            self.queue(db, 2)
            b.done(db, 1)
            self.assertEqual(self.queue(db), task)
        self.assertEqual([r["request_id"] for r in b.build_queue(self.repo, "qa")], [2])
        with self.assertRaises(ValueError), f.database() as db:
            self.queue(db, 1, "birgerlie/CodeFactory")
        with self.assertRaises(ValueError), f.database() as db:
            self.queue(db, 3, "unknown")

    def test_inert(self):
        target = f.HOME / "sentinel"
        with f.database() as db:
            b.enqueue(db, 1, self.repo, "Test", f"touch {target}")
        self.assertFalse(target.exists())
