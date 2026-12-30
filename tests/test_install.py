"""Install script tests. They use a temporary folder, never the real one."""
import os
import pty
import select
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name)
        self.link = self.bin / "mob-ops"
        self.settings = self.bin / ".zshrc"

    def install(self, *args, path=None):
        env = {**os.environ, "MOB_BIN": str(self.bin), "ZDOTDIR": str(self.bin), "SHELL": "/bin/zsh",
               "PATH": path or f"{self.bin}:{os.environ['PATH']}"}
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

    def test_other_settings_are_left_as_they_were(self):
        for before in ("alias ll='ls -l'\n", "export A=1\n\n# mine\n"):
            self.settings.write_text(before)
            self.assertEqual((self.install(), self.install()), (0, 0))
            self.assertEqual(self.settings.read_text().count(">>> mob-ops >>>"), 1)
            self.assertTrue(self.settings.read_text().startswith(before))
            self.assertEqual(self.install("--remove"), 0)
            self.assertEqual(self.settings.read_text(), before)

    def test_settings_file_we_made_is_removed(self):
        self.install()
        self.assertTrue(self.settings.exists())
        self.install("--remove")
        self.assertFalse(self.settings.exists())

    def test_edited_block_is_left_alone(self):
        text = "# >>> mob-ops >>>\nexport MINE=1\n"  # The end marker is gone.
        self.settings.write_text(text)
        self.assertNotEqual(self.install("--remove"), 0)
        self.assertEqual(self.settings.read_text(), text)

    @unittest.skipUnless(shutil.which("zsh"), "needs zsh")
    def test_tab_shows_the_saved_sessions(self):
        repo = self.bin / "it's a repo"
        for name in ("mob", "skills", "completions"):
            shutil.copytree(ROOT / name, repo / name)
        for name in ("mob-ops", "install.sh"):
            shutil.copy(ROOT / name, repo / name)
        for name in ("tab-test-one", "tab-test-two"):
            (repo / "sessions" / name).mkdir(parents=True)
            (repo / "sessions" / name / "chat.jsonl").touch()
        env = {**os.environ, "MOB_BIN": str(self.bin), "ZDOTDIR": str(self.bin), "SHELL": "/bin/zsh",
               "PATH": f"{self.bin}:{os.environ['PATH']}", "TERM": "xterm"}
        subprocess.run([str(repo / "install.sh")], env=env, check=True, capture_output=True)
        for keys in ("mob-ops --resume \t", "mob-ops --resume\t"):  # With and without the space.
            screen = self.type_in_zsh(env, keys)
            for part in ("tab-test-one", "tab-test-two", "closed, last used"):
                self.assertIn(part, screen)

    def type_in_zsh(self, env, keys):
        child, terminal = pty.fork()
        if child == 0:
            os.execvpe("zsh", ["zsh", "-i"], env)
        screen, sent, end = "", False, time.time() + 15
        try:
            while time.time() < end and "tab-test-two" not in screen:
                if select.select([terminal], [], [], 1)[0]:
                    screen += os.read(terminal, 4096).decode(errors="replace")
                elif not sent:  # Quiet for a second, so the prompt is ready.
                    os.write(terminal, keys.encode())
                    sent = True
            if select.select([terminal], [], [], 1)[0]:
                screen += os.read(terminal, 4096).decode(errors="replace")
        finally:
            os.close(terminal)
            os.waitpid(child, 0)
        return screen


if __name__ == "__main__":
    unittest.main()
