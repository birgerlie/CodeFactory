"""Engineering checks for Code Factory's flat Python application and skill library."""

import ast
import re
import unittest
from pathlib import Path

import build_roles
import factory

ROOT = Path(__file__).parent
REF = ROOT / "skills/code-factory/references"


def application_trees():
    return {
        path.stem: ast.parse(path.read_text(), filename=str(path))
        for path in sorted(ROOT.glob("*.py"))
        if not path.name.startswith("test_")
    }


def imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module.split(".")[0]


def local_graph(trees):
    # A script guarded by __main__ is a separate entry point, never run on import.
    graph = {}
    for name, tree in trees.items():
        module, script = [], []
        for node in tree.body:
            if (
                isinstance(node, ast.If)
                and ast.unparse(node.test) == "__name__ == '__main__'"
            ):
                script.extend(node.body)
                module.extend(node.orelse)
            else:
                module.append(node)
        graph[name] = (
            set(imports(ast.Module(body=module, type_ignores=[]))) & trees.keys()
        )
        if script:
            entry = (
                set(imports(ast.Module(body=script, type_ignores=[]))) & trees.keys()
            )
            if entry:
                graph[name + ":cli"] = entry | {name}
    return graph


def cyclic_edges(graph):
    """An edge is cyclic exactly when the target can reach the source."""
    result = set()
    for source, targets in graph.items():
        for target in targets:
            pending = [target]
            seen = set()
            while pending:
                current = pending.pop()
                if current == source:
                    result.add((source, target))
                    break
                if current not in seen:
                    seen.add(current)
                    pending.extend(graph[current])
    return result


# Existing module cycles only. Remove entries as dependencies disappear.
BASELINE = {
    "discovery": "learning",
    "dispatch": "forum requestflow teams",
    "forum": "dispatch",
    "learning": "discovery",
    "outreach": "requestflow",
    "pilotgate": "outreach requestflow",
    "requestflow": "dispatch outreach pilotgate",
    "teams": "dispatch",
}


class EngineeringTests(unittest.TestCase):
    def test_dependency_budget(self):
        allowed = {(s, t) for s, targets in BASELINE.items() for t in targets.split()}
        edges = cyclic_edges(local_graph(application_trees()))
        self.assertFalse(
            edges - allowed, f"New cyclic imports: {sorted(edges - allowed)}"
        )
        self.assertFalse(allowed - edges, f"Retire baseline: {sorted(allowed - edges)}")

    def test_no_cycles_in_direct_top_level_imports(self):
        trees = application_trees()
        for tree in trees.values():
            tree.body = [
                node
                for node in tree.body
                if isinstance(node, (ast.Import, ast.ImportFrom))
            ]
        self.assertFalse(cyclic_edges(local_graph(trees)))

    def test_cycle_detection_includes_deferred_imports(self):
        graph = local_graph(
            {
                "a": ast.parse("def run(): import b as other"),
                "b": ast.parse("from c import item"),
                "c": ast.parse("import a, d"),
                "d": ast.parse("import os"),
            }
        )
        self.assertEqual(cyclic_edges(graph), {("a", "b"), ("b", "c"), ("c", "a")})

    def test_entrypoint_does_not_mask_module_cycles(self):
        graph = local_graph(
            {
                "a": ast.parse("if __name__ == '__main__': import b\nelse: import c"),
                "b": ast.parse("import a"),
                "c": ast.parse("import a"),
            }
        )
        self.assertEqual(cyclic_edges(graph), {("a", "c"), ("c", "a")})
        self.assertIn("b", graph["a:cli"])

    def test_cli_and_server_stay_outside_the_core(self):
        graph = local_graph(application_trees())
        self.assertEqual(graph["factory"], {"catalog"})
        self.assertIn("mcp_server", graph["factory:cli"])
        self.assertNotIn("mcp_server", {s for s, _ in cyclic_edges(graph)})

    def test_independent_modules(self):
        graph = local_graph(application_trees())
        for module in ("viewspec", "ci_status", "project_config", "build_roles"):
            self.assertFalse(graph[module], module)
        self.assertTrue(graph["board"].isdisjoint({"dispatch", "teams"}))
        self.assertNotIn("teams", graph["portfolio"])

    def test_python_names(self):
        for module, tree in application_trees().items():
            self.assertRegex(module, r"^[a-z][a-z0-9_]*$")
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.assertRegex(node.name, r"^[a-z_][a-z0-9_]*$", module)
                elif isinstance(node, ast.ClassDef):
                    self.assertRegex(node.name, r"^_?[A-Z][A-Za-z0-9]*$", module)

    def test_integration_workflow_and_worker_cards(self):
        cards = {
            "existing-system-first": ("plan", "manager"),
            "pattern-discovery": ("arkitektur", "architect"),
            "integration-strategy": ("forenkle", "refactor"),
            "design-continuity": ("design", "design"),
            "integration-review": ("review", "review"),
        }
        roles = build_roles.bundle()
        flow = factory.library("flows/integrasjon")
        self.assertIn("flows/integrasjon.md", factory.library("SKILL"))
        for name, (workflow, role) in cards.items():
            with self.subTest(card=name):
                link = f"engineering/{name}.md"
                self.assertIn(link, flow)
                self.assertIn(link, factory.library("flows/" + workflow))
                self.assertIn(factory.library("engineering/" + name), roles[role])

    def test_standard_links_and_roles(self):
        index = factory.library("engineering/index")
        bundled = build_roles.bundle()
        for path in (REF / "engineering").glob("*.md"):
            if path.stem != "index":
                self.assertIn(f"]({path.name})", index)
            if path.stem not in {"index", "audit"}:
                self.assertTrue(
                    any(path.read_text() in text for text in bundled.values()), path
                )
        for path in REF.parent.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+\.md)\)", path.read_text()):
                if "://" not in link:
                    self.assertTrue((path.parent / link).is_file(), (path, link))
        for flow in ("arkitektur", "bygg", "review", "audit"):
            self.assertIn("engineering/index.md", factory.library("flows/" + flow))


if __name__ == "__main__":
    trees = application_trees()
    graph = local_graph(trees)
    cyclic = cyclic_edges(graph)
    raw = {name: set(imports(tree)) & trees.keys() for name, tree in trees.items()}
    print(
        "All file imports, including script-only paths:",
        len(cyclic_edges(raw)),
        "cyclic",
    )
    print(
        len(trees),
        "modules plus CLI,",
        sum(map(len, graph.values())),
        "edges,",
        len(cyclic),
        "cyclic",
    )
    for module, dependencies in graph.items():
        print(
            module,
            " ".join(
                t + ("*" if (module, t) in cyclic else "") for t in sorted(dependencies)
            ),
        )
