"""Clean-up tests, on made-up sessions in a temporary folder."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.engine import stats, thread  # noqa: E402
from mob.session import session  # noqa: E402
from mob.terminal import cleanup  # noqa: E402

DAY = 24 * 60 * 60


class CleanUpTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.opened = []
        patch = mock.patch.object(cleanup, "open_now", lambda: self.opened)
        patch.start()
        self.addCleanup(patch.stop)

    def age(self, path, days):
        when = time.time() - days * DAY
        for item in [*path.rglob("*"), path]:
            os.utime(item, (when, when))

    def record(self, number, days):
        folder, report = self.home / "threads" / number, self.home / "reports" / f"{number}.md"
        folder.mkdir(parents=True)
        report.parent.mkdir(exist_ok=True)
        (folder / "log.jsonl").write_text("{}\n")
        report.write_text("report")
        self.age(folder, days)
        self.age(report, days)

    def chat(self, name, days, *numbers):
        made = session.Session(self.home, name)
        made.create()
        made.handoff_file.write_text("# Handoff")
        for number in numbers:
            made.add("thread", number)
            self.record(number, days)
        self.age(made.file.parent, days)

    def clean(self, reply="yes"):
        self.screen = io.StringIO()
        with contextlib.redirect_stdout(self.screen):
            return cleanup.run(self.home, reply if callable(reply) else lambda question: reply)

    def left(self):
        return sorted(str(path.relative_to(self.home)) for folder in ("sessions", "threads", "reports")
                      for path in (self.home / folder).glob("[!.]*"))

    def test_yes_deletes_only_what_is_old(self):
        self.chat("rental", 4, "0001", "0002")
        self.chat("homelab", 2, "0003")
        self.record("0004", 5)   # a quick question
        self.record("0005", 0)
        message = self.clean()
        self.assertEqual(self.left(), ["reports/0003.md", "reports/0005.md", "sessions/homelab",
                                       "threads/0003", "threads/0005"])
        self.assertIn("rental: 2 requests", self.screen.getvalue())
        self.assertNotIn("homelab", self.screen.getvalue())
        self.assertEqual(message, "Done. Deleted 1 session and the records of 3 requests. Their numbers are in stats.jsonl.")

    def test_anything_but_yes_deletes_nothing(self):
        def no_keyboard(question):
            raise EOFError
        self.chat("rental", 4, "0001")
        before = self.left()
        for reply in ("", "no", "yes please delete", "go", no_keyboard):
            self.assertEqual(self.clean(reply), "OK, nothing was deleted.")
            self.assertEqual(self.left(), before)
            self.assertFalse((self.home / "stats.jsonl").exists())

    def test_open_session_keeps_its_old_records(self):
        self.chat("rental", 9, "0001")
        self.opened = ["rental"]
        self.assertIn("Nothing to clean up", self.clean())
        self.assertEqual(len(self.left()), 3)

    def test_recent_session_keeps_its_old_records(self):
        self.chat("rental", 9, "0001")
        os.utime(self.home / "sessions/rental/chat.jsonl")
        self.assertIn("Nothing to clean up", self.clean())

    def test_session_opened_during_the_question_stays(self):
        self.chat("rental", 4, "0001")
        self.chat("homelab", 4, "0002")

        def open_it_then_say_yes(question):
            self.opened = ["rental"]
            return "yes"
        self.clean(open_it_then_say_yes)
        self.assertEqual(self.left(), ["reports/0001.md", "sessions/rental", "threads/0001"])

    def log(self, number, *steps, time="2026-12-20T10:00:00Z"):
        lines = [json.dumps({"time": time, **step}) for step in steps]
        self.record(number, 4)
        (self.home / "threads" / number / "log.jsonl").write_text("\n".join(lines) + '\n{"cut of')
        self.age(self.home / "threads" / number, 4)

    def stats(self):
        return [json.loads(line) for line in (self.home / "stats.jsonl").read_text().splitlines()]

    def test_numbers_are_kept_and_words_are_not(self):
        call = {"what": "model call", "prompt": "SECRET", "output": "SECRET", "tokens_in": 500, "tokens_out": 50,
                "seconds": 1.5, "handed_over": 40, "instructions": "0123456789ab"}
        self.chat("secret-name", 4)
        self.log("0001", {"who": "user", "what": "asked", "text": "SECRET"}, {**call, "who": "navigator"},
                 {"who": "scout", "what": "tool", "tool": "mac-checkup.look",
                  "facts": {"disk": {"reading": "SECRET", "status": "ok"}}},
                 {**call, "who": "scout"}, {"who": "code", "what": "draft refused", "attempt": 1, "problems": ["SECRET"]},
                 {"who": "code", "what": "finished", "result": "checked", "calls": 2, "tokens": 1100, "seconds": 4.2,
                  "message": "SECRET"})
        self.clean()
        used = {"tokens_in": 500, "tokens_out": 50, "seconds": 1.5, "handed_over": 40, "instructions": "0123456789ab"}
        self.assertEqual(self.stats(), [{
            "id": "0001", "started": "2026-12-20T10:00:00Z", "result": "checked", "seconds": 4.2, "tokens": 1100,
            "refused": 1, "skill": "mac-checkup", "checks": ["disk"],
            "calls": [{"who": "navigator", **used}, {"who": "scout", **used}]}])
        self.assertNotIn("secret", (self.home / "stats.jsonl").read_text().lower())
        self.assertEqual(self.left(), [])

    def test_words_in_a_number_field_are_dropped(self):
        words = "My address is 1 Main St"
        self.log("0001", {"who": words, "what": "model call", "tokens_in": words, "seconds": [words], "instructions": words},
                 {"what": "tool", "tool": words, "facts": {words: {}}}, {"what": "finished", "result": words}, time=words)
        self.clean()
        self.assertNotIn("Main", (self.home / "stats.jsonl").read_text())

    def test_a_reused_number_is_a_new_request_but_a_repeat_is_not(self):
        asked = {"who": "user", "what": "asked"}
        for time in ("2026-12-01T10:00:00Z", "2026-12-20T10:00:00Z", "2026-12-20T10:00:00Z"):
            self.log("0001", asked, time=time)
            self.clean()
        self.assertEqual([entry["started"][:10] for entry in self.stats()], ["2026-12-01", "2026-12-20"])
        self.assertEqual(self.stats()[0]["result"], "unfinished")

    def test_nothing_is_deleted_if_the_numbers_cannot_be_saved(self):
        self.chat("rental", 4, "0001")
        before = self.left()
        with mock.patch.object(stats, "keep", side_effect=OSError(28, "No space left on device")), \
                self.assertRaisesRegex(session.SessionError, "No space left on device. So I deleted nothing"):
            self.clean()
        self.assertEqual(self.left(), before)

    def test_waits_for_a_running_request(self):
        self.chat("rental", 4, "0001")
        with thread.one_at_a_time(self.home / "threads"), self.assertRaises(thread.Busy):
            self.clean()
        self.assertEqual(len(self.left()), 3)

    def test_leaves_files_it_did_not_make(self):
        outside = self.home / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("mine")
        for folder in ("sessions", "threads", "reports"):
            (self.home / folder).mkdir()
        (self.home / "sessions/linked").symlink_to(outside)
        (self.home / "threads/0009").symlink_to(outside)
        (self.home / "reports/my-notes.md").write_text("mine")
        self.age(self.home / "reports", 9)
        self.age(outside, 9)
        self.assertIn("Nothing to clean up", self.clean())
        self.assertTrue((outside / "keep.txt").exists())

    def test_nothing_there_yet(self):
        self.assertIn("Nothing to clean up", self.clean())


class OpenNowTest(unittest.TestCase):
    def ask_tmux(self, code, out="", err=""):
        result = subprocess.CompletedProcess([], code, out, err)
        with mock.patch.object(cleanup.watch, "tmux", return_value=result), \
                mock.patch.object(cleanup.shutil, "which", return_value="tmux"):
            return cleanup.open_now()

    def test_stops_when_tmux_cannot_say(self):
        self.assertEqual(self.ask_tmux(0, "rental\nhomelab\n"), ["rental", "homelab"])
        self.assertEqual(self.ask_tmux(1, err="no server running on /tmp/x"), [])
        with self.assertRaises(session.SessionError):
            self.ask_tmux(1, err="permission denied")


if __name__ == "__main__":
    unittest.main()
