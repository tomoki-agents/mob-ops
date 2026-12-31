"""The commit check, with real commits in a temporary git repo."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CommitCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.hooksPath", str(ROOT / "hooks"))

    def git(self, *command):
        env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                               *command], cwd=self.repo, env=env, capture_output=True, text=True)

    def commit(self, message):
        return self.git("commit", "-q", "--allow-empty", "-m", message)

    def saved(self):
        return self.git("log", "--format=%s").stdout.splitlines()

    def test_a_message_that_is_not_conventional_is_stopped(self):
        (self.repo / "work.txt").write_text("my work")
        self.git("add", ".")
        result = self.git("commit", "-q", "-m", "fixed stuff")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Yours:   fixed stuff", result.stderr)
        self.assertIn("Example: fix: show the right disk space", result.stderr)
        self.assertEqual(self.saved(), [])
        self.assertEqual(self.git("status", "--porcelain").stdout, "A  work.txt\n")     # nothing is lost

    def test_a_conventional_message_is_saved(self):
        result = self.commit("feat(chat): say hello\n\nFixed stuff in the body is fine.")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.saved(), ["feat(chat): say hello"])

    def test_messages_that_git_writes_are_saved(self):
        self.commit("feat: start")
        self.git("switch", "-q", "-c", "work")
        (self.repo / "more.txt").write_text("more")
        self.git("add", ".")
        self.commit("feat: more")
        self.git("switch", "-q", "main")
        self.assertEqual(self.git("merge", "-q", "--no-ff", "--no-edit", "work").returncode, 0)
        self.assertEqual(self.git("revert", "--no-edit", "work").returncode, 0)
        self.assertEqual(len(self.saved()), 4)


if __name__ == "__main__":
    unittest.main()
