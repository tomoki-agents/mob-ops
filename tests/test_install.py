"""Install script tests. They use a temporary folder, never the real one."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name)
        self.link = self.bin / "mob-ops"

    def install(self, *args, path=None):
        env = {**os.environ, "MOB_BIN": str(self.bin), "PATH": path or f"{self.bin}:{os.environ['PATH']}"}
        return subprocess.run([str(ROOT / "install.sh"), *args], env=env, capture_output=True).returncode

    def test_install_twice_then_remove(self):
        self.assertEqual((self.install(), self.install()), (0, 0))
        self.assertEqual(self.link.resolve(), ROOT / "mob-ops")
        env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"}
        shown = subprocess.run(["mob-ops", "--help"], env=env, cwd="/", capture_output=True, text=True).stdout
        self.assertIn("Example: mob-ops rental", shown)
        self.assertEqual((self.install("--remove"), self.install("--remove")), (0, 0))
        self.assertFalse(self.link.is_symlink())
        self.assertTrue((ROOT / "mob-ops").exists())

    def test_someone_elses_command_is_left_alone(self):
        self.link.write_text("theirs")
        self.assertEqual((self.install(), self.install("--remove")), (1, 1))
        self.assertEqual(self.link.read_text(), "theirs")

    def test_folder_must_be_on_the_path(self):
        self.assertEqual(self.install(path="/usr/bin:/bin"), 1)
        self.assertFalse(self.link.is_symlink())


if __name__ == "__main__":
    unittest.main()
