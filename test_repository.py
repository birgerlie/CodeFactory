"""Exercise the installed helper in isolated, synthetic Git worktrees."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SKILL = Path(__file__).resolve().parent / "skills/code-factory"
HELPER = SKILL / "scripts/repository.py"


class RepositoryTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="project with spaces ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Example")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", "/dev/null")
        self.state = self.root / ".git/codefactory"
        self.source = self.root / "order.py"
        self.source.write_text("original")

    def git(self, *args):
        subprocess.check_call(["git", *args], cwd=self.root)

    def helper(self, *args, cwd=None):
        return json.loads(
            subprocess.check_output(
                [sys.executable, HELPER, *args], cwd=cwd or self.root
            )
        )

    def test_workflows(self):
        entry = (SKILL / "SKILL.md").read_text()
        for key in [
            "onboard",
            "understand",
            "conventions",
            "patterns",
            "references",
            "impact",
            "consistency",
            "refresh",
            "health",
        ]:
            link = f"references/flows/{key}.md"
            self.assertIn(link, entry)
            self.assertTrue((SKILL / link).is_file())

    def test_read_only_and_unborn(self):
        (self.root / ".gitignore").write_text(".env\n")
        (self.root / ".env").write_text("synthetic")
        result = self.helper()
        self.assertIsNone(result["baseline"])
        self.assertEqual(result["revision"], "unborn")
        self.assertNotIn(".env", result["changes"])
        self.assertFalse(self.state.exists())
        self.helper("snapshot")
        self.git("add", ".")
        self.git("commit", "-qm", "Initial")
        self.assertEqual(self.helper()["changes"], {})

    def test_refresh_across_revisions(self):
        self.git("add", ".")
        self.git("commit", "-qm", "Initial")
        self.helper("snapshot")
        self.source.rename(self.root / "invoice.py")
        self.git("add", "-A")
        self.git("commit", "-qm", "Move")
        (self.root / "tests").mkdir()
        (self.root / "tests/order.py").write_text("check")
        (self.root / "pyproject.toml").write_text("")
        self.git("add", "pyproject.toml")
        result = self.helper(cwd=self.root / "tests")
        self.assertNotEqual(result["revision"], result["baseline"]["revision"])
        self.assertEqual(
            result["changes"],
            {
                "order.py": "Deleted",
                "invoice.py": "Added",
                "pyproject.toml": "Added",
                "tests/order.py": "Added",
            },
        )
        self.assertEqual(
            result["review"], ["Dependencies", "Implementation", "Testing"]
        )
        self.helper("snapshot")
        self.assertEqual(self.helper()["changes"], {})

    def test_local_changes_and_report(self):
        self.git("add", ".")
        self.helper("snapshot", "--architecture", "<script>demo</script>")
        manifest = self.state / "manifest.json"
        before = manifest.read_bytes()
        self.source.write_text("uncommitted")
        (self.root / "odd & name").write_text("sample")
        result = self.helper("health")
        self.assertEqual(result["changes"]["order.py"], "Modified")
        page = Path(result["report"]).read_text()
        self.assertIn("odd &amp; name", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("uncommitted", page)
        self.assertEqual(manifest.read_bytes(), before)
        self.helper("snapshot")
        self.assertEqual(self.helper()["changes"], {})
        self.source.write_text("next change")
        self.assertEqual(self.helper()["changes"], {"order.py": "Modified"})

    def test_link_target_is_never_read(self):
        self.source.unlink()
        self.source.symlink_to("absent")
        self.helper("snapshot")
        (self.root / "absent").write_text("example")
        self.assertEqual(self.helper()["changes"], {"absent": "Added"})


if __name__ == "__main__":
    unittest.main()
