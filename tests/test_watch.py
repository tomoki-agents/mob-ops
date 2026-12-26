"""Watch window tests. The tmux test uses its own private tmux server."""
import itertools
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob import watch  # noqa: E402

SCOUT = {"who": "scout", "what": "model call", "seconds": 1.5, "tokens_in": 100, "tokens_out": 20,
         "output": json.dumps({"headline": "Fine.", "lines": [{"check": "disk", "text": "Lots free."}], "missing": ""})}
CRITIC = {**SCOUT, "who": "critic", "output": json.dumps({"verdicts": [
    {"line": 1, "supported": True, "reason": ""}, {"line": 2, "supported": False, "reason": "wrong mood"}]})}


class WatchTest(unittest.TestCase):
    def test_describe(self):
        self.assertEqual(watch.describe(SCOUT), '"Fine."\n  - Lots free.\ndone in 1.5s')
        self.assertEqual(watch.describe(CRITIC), "  line 1: ok\n  line 2: NO, wrong mood\ndone in 1.5s")
        self.assertIn("nonsense", watch.describe({**SCOUT, "output": "nonsense"}))
        self.assertIsNone(watch.describe({"who": "code", "what": "draft refused"}))

    def test_totals(self):
        totals = watch.Totals()
        totals.add(SCOUT)
        totals.add(CRITIC)
        self.assertIn("240 tokens", totals.add({"who": "code", "what": "finished", "result": "checked", "seconds": 4}))

    def test_clean_removes_terminal_codes(self):
        self.assertEqual(watch.clean("a\x1b[2J\nb"), "a [2J\nb")

    def test_steps_follow_new_threads_and_half_written_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for number, text in ((1, '{"n": 0}\n'), (2, '{"n": 1}\n{"n"'), (3, '{"n": 3}\n')):
                (folder / f"{number:04d}").mkdir()
                (folder / f"{number:04d}" / "log.jsonl").write_text(text)
            shutil.rmtree(folder / "0003")

            def later(_):
                # While the watcher waits, finish the half-written line, then start a new thread.
                with open(folder / "0002" / "log.jsonl", "a") as handle:
                    handle.write(': 2}\n' if not (folder / "done").exists() else "")
                if (folder / "done").exists():
                    (folder / "0003").mkdir(exist_ok=True)
                    (folder / "0003" / "log.jsonl").write_text('{"n": 3}\n')
                (folder / "done").touch()
            with mock.patch.object(time, "sleep", later):
                found = list(itertools.islice(watch.steps(folder, 1), 3))
        self.assertEqual(found, [("0002", {"n": 1}), ("0002", {"n": 2}), ("0003", {"n": 3})])

    @unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
    def test_window_has_a_pane_for_each_agent(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(watch, "NAME", "mob-ops-test"):
            program = Path(tmp) / "stand-in"
            program.write_text("import sys, time\nprint(sys.argv[1:], flush=True)\ntime.sleep(30)\n")
            self.addCleanup(watch.tmux, "kill-server", check=False)
            watch.build(program, "it's $HOME; `date`", 7)
            self.assertTrue(watch.is_open())
            roles = watch.tmux("list-panes", "-t", "mob-ops-test", "-F", "#{@role}").stdout.splitlines()
            self.assertEqual(roles, ["YOU + NAVIGATOR", "SCOUT", "CRITIC", "DRIVER", "TOKENS / TIME"])
            for _ in range(50):
                screen = watch.tmux("capture-pane", "-p", "-J", "-t", "mob-ops-test:0.0", check=False).stdout
                if "date" in screen:
                    break
                time.sleep(0.1)
            self.assertIn("it's $HOME; `date`", screen)  # The question reaches it untouched.
            watch.close()
            self.assertFalse(watch.is_open())


if __name__ == "__main__":
    unittest.main()
