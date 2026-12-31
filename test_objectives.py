"""Synthetic acceptance tests for versioned objectives, no external services."""
import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import factory
import objectives

P = "birgerlie/CNE"
Q = "birgerlie/Day2"


class ObjectiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = patch.object(factory, "HOME", Path(self.tmp.name))
        self.home.start()
        self.addCleanup(self.home.stop)
        self.owner = objectives.owner_identity("123")
        self.agent = objectives.agent_identity(P)
        self.root = self.create("Root", "root")

    def create(self, title, key, parent=None):
        return objectives.create_objective(
            self.owner, P, title, "Outcome", "Metric", ["No deployment"],
            key, parent_id=parent, why="User value"
        )

    def propose(self, node, revision=1, **changes):
        return objectives.propose_objective_change(
            self.agent, P, node, revision, changes, "Synthetic reason", []
        )

    def test_history_tree_and_impact(self):
        first = self.create("First", "first", self.root["id"])
        second = self.create("Second", "second", self.root["id"])
        task = factory.task(P, "qa", first["id"], "qa", "test", "why", "pass")
        dependent = factory.task(P, "qa", second["id"], "qa", "dependent", "why", "pass")
        factory.relate(P, "qa", dependent, "dependsOn", task, "test", "dependency")
        proposal = self.propose(first["id"], title="Updated")
        self.assertEqual(set(proposal["impact"]["tasks"]), {task, dependent})
        result = objectives.decide_objective_change(
            self.owner, P, proposal["id"], 1, "approve", "Reviewed"
        )
        self.assertEqual(result["revision"], 2)
        current = objectives.get_objective(self.agent, P, first["id"], True)
        self.assertEqual([r["title"] for r in current["history"]], ["First", "Updated"])
        self.assertEqual(current["id"], first["id"])
        self.assertEqual(len(objectives.list_objectives(self.agent, P)), 3)

    def test_rejection_and_agent_authority(self):
        proposal = self.propose(self.root["id"], title="Bad")
        with self.assertRaises(PermissionError):
            objectives.decide_objective_change(self.agent, P, proposal["id"], 1, "approve", "No")
        objectives.decide_objective_change(self.owner, P, proposal["id"], 1, "reject", "Not needed")
        item = objectives.get_objective(self.owner, P, self.root["id"], True)
        self.assertEqual(item["revision"], 1)
        self.assertEqual(item["proposals"][0]["decision"], "reject")
        with self.assertRaises(ValueError):
            objectives.decide_objective_change(self.owner, P, proposal["id"], 1, "approve", "No")

    def test_project_isolation_and_tree(self):
        with self.assertRaises(PermissionError):
            objectives.list_objectives(self.agent, Q)
        with self.assertRaises(ValueError):
            objectives.get_objective(self.owner, Q, self.root["id"])
        with self.assertRaises(ValueError):
            self.create("Duplicate root", "other")
        child = self.create("Child", "child", self.root["id"])
        with self.assertRaises(ValueError):
            self.propose(self.root["id"], parent_id=child["id"])
        with self.assertRaises(ValueError):
            self.propose(child["id"], parent_id=child["id"])

    def test_concurrent_decisions(self):
        proposals = [self.propose(self.root["id"], title=title) for title in ("A", "B")]
        def approve(proposal):
            try:
                return objectives.decide_objective_change(
                    self.owner, P, proposal["id"], 1, "approve", "Reviewed"
                )["revision"]
            except ValueError:
                return "conflict"
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            result = list(pool.map(approve, proposals))
        self.assertCountEqual(result, [2, "conflict"])

    def test_impact_changes_and_rollback(self):
        proposal = self.propose(self.root["id"], title="New")
        task = factory.task(P, "qa", self.root["id"], "qa", "test", "why", "pass")
        with self.assertRaises(ValueError):
            objectives.decide_objective_change(
                self.owner, P, proposal["id"], 1, "approve", "Reviewed"
            )
        self.assertEqual(objectives.get_objective(self.owner, P, self.root["id"])["revision"], 1)
        fresh = self.propose(self.root["id"], title="New")
        self.assertIn(task, fresh["impact"]["tasks"])
        with patch.object(factory, "edge", side_effect=RuntimeError("synthetic rollback")):
            with self.assertRaises(RuntimeError):
                objectives.decide_objective_change(
                    self.owner, P, fresh["id"], 1, "approve", "Reviewed"
                )
        self.assertEqual(objectives.get_objective(self.owner, P, self.root["id"])["revision"], 1)
        self.assertEqual(objectives.decide_objective_change(
             self.owner, P, fresh["id"], 1, "approve", "Reviewed")["revision"], 2)

    def test_additive_migration_and_idempotency(self):
        old = factory.goal(P, "qa", "old", "user", "outcome", "why", "metric", "test")
        before = factory.triples(P)
        self.assertEqual(self.create("Root", "root")["id"], self.root["id"])
        with self.assertRaises(ValueError):
            self.create("Different", "root")
        self.assertEqual(factory.triples(P), before)
        self.assertTrue(any(r["subject"] == old for r in before))


class MigrationAndBoundaryTests(unittest.TestCase):
    def test_migrate_preexisting_database(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as directory:
            with sqlite3.connect(Path(directory) / "factory.sqlite") as db:
                db.executescript("""
                CREATE TABLE events(id INTEGER PRIMARY KEY, project TEXT, topic TEXT,
                    actor TEXT, recipient TEXT, kind TEXT, body TEXT, source TEXT,
                    created TEXT DEFAULT CURRENT_TIMESTAMP, dedup TEXT UNIQUE);
                CREATE TABLE edges(event INTEGER REFERENCES events, subject TEXT,
                    relation TEXT, object TEXT, UNIQUE(event,subject,relation,object));
                INSERT INTO events VALUES(1,'birgerlie/CNE','old','qa','all','goal',
                    'why','synthetic',CURRENT_TIMESTAMP,NULL);
                INSERT INTO edges VALUES(1,'goal:1','improves','outcome:old');
                """)
            with patch.object(factory, "HOME", Path(directory)):
                before = factory.triples(P)
                owner = objectives.owner_identity("123")
                root = objectives.create_objective(owner, P, "Root", "Outcome", "Metric",
                    [], "key", why="Value")
                self.assertNotEqual(root["id"], "goal:1")
                self.assertEqual(factory.triples(P)[:1], before)

    def test_agent_scope_and_evidence(self):
        import os
        import objective_api

        with tempfile.TemporaryDirectory() as directory, patch.object(factory, "HOME", Path(directory)):
            owner = objectives.owner_identity("123")
            root = objectives.create_objective(owner, P, "Root", "Outcome", "Metric",
                [], "key", why="Value")
            with patch.dict(os.environ, {"FACTORY_OBJECTIVE_AGENT_PROJECT": ""}):
                with self.assertRaises(PermissionError):
                    objective_api.list_objectives(P)
            with patch.dict(os.environ, {"FACTORY_OBJECTIVE_AGENT_PROJECT": P}):
                with self.assertRaises(PermissionError):
                    objective_api.list_objectives(Q)
                evidence = objective_api.record_objective_evidence(
                    P, root["id"], 1, 2, 3, "count", "v1", "synthetic"
                )
                proposal = objective_api.propose_objective_change(
                    P, root["id"], 1, {"title": "New"}, "Reason", [evidence["id"]]
                )
                data = objective_api.get_objective(P, root["id"])
                self.assertEqual(data["evidence"][0]["verification"], "reported")
                self.assertEqual(data["proposals"][0]["id"], proposal["id"])
                self.assertEqual(data["revision"], 1)


if __name__ == "__main__":
    unittest.main()
