"""Session and window tests. The tmux test uses its own private tmux server."""
import contextlib
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.harness import color, request, session, watch  # noqa: E402
from mob.orchestration import handoff

SCOUT = {"who": "scout", "what": "model call", "seconds": 1.5, "tokens_in": 100, "tokens_out": 20,
         "output": json.dumps({"headline": "Fine.", "lines": [{"check": "disk", "text": "Lots free."}], "missing": ""})}
CRITIC = {**SCOUT, "who": "critic", "output": json.dumps({"verdicts": [
    {"line": 1, "supported": True, "reason": ""}, {"line": 2, "supported": False, "reason": "wrong mood"}]})}


class WatchTest(unittest.TestCase):
    def test_describe(self):
        green, red, gray = color.STATUS["ok"], color.STATUS["problem"], color.QUIET
        self.assertEqual(watch.describe(SCOUT), [('"Fine."', None), ("  - Lots free.", None), ("done in 1.5s", gray)])
        self.assertEqual(watch.describe(CRITIC), [
            ("  line 1: ok", green), ("  line 2: NO, wrong mood", red), ("done in 1.5s", gray)])
        self.assertIn(("nonsense", red), watch.describe({**SCOUT, "output": "nonsense"}))
        self.assertEqual(watch.describe({"who": "code", "what": "draft refused"}), [])
        look = {"who": "scout", "what": "tool", "tool": "checkup.look",
                "facts": {"disk": {"reading": "6% free", "status": "problem"}}}
        self.assertEqual(watch.describe(look), [("  disk: 6% free [problem]", red)])

    def test_feed_names_each_worker_once_per_step(self):
        self.assertEqual(watch.feed(SCOUT), [("scout", '"Fine."', None), ("", "  - Lots free.", None),
                                             ("", "done in 1.5s", color.QUIET)])
        self.assertEqual(watch.feed({**SCOUT, "who": "navigator", "output": "{}"}), [("navigator", "done in 1.5s", color.QUIET)])
        self.assertEqual(watch.feed({"who": "user", "what": "asked", "text": "hi"}), [])
        for who, output, line in (("driver", {"text": "Two words.", "unknown": []}, "  wrote a draft of 2 words"),
                                  ("critic", {"problems": []}, "  found no mistakes"), ("critic", {"problems": [{"what": "Too long.", "serious": False}]}, "  optional: Too long."),
                                  ("critic", {"problems": [{"what": "False.", "serious": True}]}, "  SERIOUS: False.")):
            self.assertEqual(watch.feed({**SCOUT, "who": who, "output": json.dumps(output)})[0][:2], (who, line))
        for step, who, line in (({"what": "safety gate", "file": "a.md", "problems": ["it is there"]}, "gate", "refused: it is there"),
                                ({"what": "safety gate", "file": "a.md", "problems": []}, "gate", "all checks passed for a.md"),
                                ({"what": "draft refused", "problems": ["too short"]}, "code", "draft refused: too short"),
                                ({"what": "blocked", "reason": "extra field"}, "code", "blocked: extra field"),
                                ({"what": "big job", "reasons": ["it is long"]}, "code", "big job: it is long")):
            self.assertEqual(watch.feed({"who": "code", **step})[0][:2], (who, line))
        self.assertEqual(watch.feed({"who": "code", "what": "slice", "number": 1}), [])
        saved = {"who": "driver", "what": "tool", "tool": "save_draft", "file": "homelab/drafts/cats.md"}
        self.assertEqual(watch.feed(saved)[0][1], "saved homelab/drafts/cats.md")
        end = {"who": "code", "what": "finished", "result": "blocked", "calls": 1, "tokens": 1240}
        self.assertEqual(watch.feed({**end, "seconds": 4}), [("done", "blocked  (1,240 tokens, 1 call, 4s)", color.STATUS["problem"])])
        self.assertEqual(watch.feed(end)[0][1], "blocked  (1,240 tokens, 1 call)")     # stopped by the user: no time

    def test_homelab_shows_readings_and_what_the_chat_used(self):
        looks = mock.Mock(EVERY=0, LABELS={"disk": "Disk"}, look=lambda: {"disk": {"reading": "6% free", "status": "problem"}})
        pages = mock.Mock(spec=["read"])
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            current = session.Session(home, "rental")
            current.create()
            for number, text in (("0001", json.dumps({"time": "2026-12-30T10:00:00Z", **SCOUT, "tokens_in": 1180}) + "\n"), ("0002", '{"wh')):
                (home / "threads" / number).mkdir(parents=True)
                (home / "threads" / number / "log.jsonl").write_text(text)
                current.add("thread", number)
            current.add("thread", "0003")       # its log was deleted
            lines = watch.homelab(current, home / "threads", {"mac": looks, "explain": pages})
        self.assertEqual(lines[0], ("Disk      6% free", color.STATUS["problem"]))
        self.assertIn(("This chat 1 request, 1,200 tokens", None), lines)

    def test_color_only_on_a_screen_and_can_be_turned_off(self):
        screen = mock.Mock(isatty=lambda: True)
        with mock.patch.dict(os.environ):
            os.environ.pop("NO_COLOR", None)
            self.assertEqual(color.paint("hi", 35, bold=True, stream=screen), "\033[1;38;5;35mhi\033[0m")
            self.assertEqual(color.paint("hi", 35, stream=io.StringIO()), "hi")
            os.environ["NO_COLOR"] = "1"
            self.assertEqual(color.paint("hi", 35, stream=screen), "hi")

    def test_clean_removes_terminal_codes(self):
        self.assertEqual(watch.clean("a\x1b[2J\nb"), "a [2J\nb")

    def test_steps_replay_the_last_few_then_follow_new_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            current = session.Session(home, "rental")
            current.create()

            def write(number, text):
                (home / "threads" / number).mkdir(parents=True, exist_ok=True)
                with open(home / "threads" / number / "log.jsonl", "a") as handle:
                    handle.write(text)
            done = '{"what": "finished"}\n'
            for number in ("0001", "0002", "0003", "0005"):    # 0004 belongs to another session
                current.add("thread", number)
                if number != "0003":                           # its log was deleted
                    write(number, done)
            current.add("thread", "0006")
            write("0006", '{"what": "a"}\n{"wh')               # half-written, then it crashes
            later = iter([lambda: write("0006", 'at": "b"}\n'),
                          lambda: (write("0007", done), current.add("thread", "0007"))])
            with mock.patch.object(time, "sleep", lambda _: next(later)()):
                found = [(n, step["what"]) for n, step in
                         itertools.islice(watch.steps(current, home / "threads"), 4)]
        self.assertEqual(found, [("0005", "finished"), ("0006", "a"), ("0006", "b"),
                                 ("0007", "finished")])

    @unittest.skipUnless(shutil.which("tmux"), "tmux is not installed")
    def test_window_has_three_panes(self):
        # A private server per run. Cleanup names it directly, so it can never reach real sessions.
        socket = f"mob-ops-test-{os.getpid()}"
        self.addCleanup(subprocess.run, ["tmux", "-L", socket, "kill-server"], capture_output=True)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(watch, "SOCKET", socket):
            program = Path(tmp) / "stand-in"
            program.write_text("import time\ntime.sleep(30)\n")
            watch.build(program, "rental")
            watch.build(program, "rental-2")
            roles = watch.tmux("list-panes", "-t", "=rental:", "-F", "#{@role}").stdout.splitlines()
            self.assertEqual(roles, ["RENTAL: YOU + NAVIGATOR", "ACTIVITY", "HOMELAB"])
            watch.close("rental")
            self.assertEqual(watch.all_open(), ["rental-2"])
            self.assertFalse(watch.is_open("rental"))    # It must not match rental-2.


class SessionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.session = session.Session(self.home, "rental")
        self.notes = []
        self.move = mock.Mock()

    def chat(self, *typed, run=None):
        """Type these lines into a chat. An exception in the list is raised instead."""
        leave, out = mock.Mock(), io.StringIO()

        def reply(home, question, show, started, note):
            started("0001")
            self.notes.append(note)
            return f"answer to {question}", mock.Mock(memory=f"Asked: {question}", job=None)
        with mock.patch("builtins.input", side_effect=[*typed, "/close"]), \
                mock.patch.object(request, "run", run or reply), contextlib.redirect_stdout(out):
            session.chat(self.session, leave, lambda: None, self.move)
        return out.getvalue(), leave

    def test_plan_needs_a_request(self):
        self.assertIn("Put your request after it", self.chat("/plan")[0])
        self.assertEqual(self.chat("/plan tidy my notes")[0].count("answer to /plan tidy my notes"), 1)

    def test_chat_is_saved_and_shown_again(self):
        self.chat("how is my disk?")
        self.assertEqual([(e["who"], e["text"]) for e in self.session.history()], [
            ("you", "how is my disk?"), ("thread", "0001"), ("memory", "Asked: how is my disk?"),
            ("mob", "answer to how is my disk?")])
        screen, _ = self.chat()
        self.assertIn("you > how is my disk?", screen)
        self.assertIn("mob > answer to how is my disk?", screen)

    def test_note_carries_over_and_stays_short(self):
        self.chat("one", "two")
        self.chat("three", "four", "five")       # closed and resumed in between
        self.assertEqual(self.notes[:3], ["", "- Most recent: Asked: one", "- Earlier: Asked: one\n- Most recent: Asked: two"])
        self.assertEqual(self.notes[4], "- Earlier: Asked: two\n- Earlier: Asked: three\n- Most recent: Asked: four")

    def rolls(self):
        return [entry["text"] for entry in self.session.history() if entry["who"] == "roll"]

    def nearly_full(self):
        self.chat(*(str(number) for number in range(1, session.ROLL_AFTER)))

    def test_offer_comes_when_the_chat_is_full(self):
        self.nearly_full()
        self.assertEqual(self.rolls(), [])
        screen, _ = self.chat("25")
        self.assertEqual((screen.count("fresh session"), self.rolls()), (1, ["offered"]))

    def test_nothing_changes_without_go(self):
        self.nearly_full()
        self.chat("25")
        self.chat("/help", "11")                 # after a resume, just keep chatting
        self.assertEqual((self.rolls(), self.notes[-1].count("Asked")), (["offered"], 3))
        self.chat("no")                          # the offer is over, so this is an ordinary message
        self.assertEqual(self.notes[-1].count("Asked"), 3)
        self.chat(*"3456789")
        self.assertEqual(self.rolls(), ["offered"])
        self.chat("20")                          # ten more requests, so it asks again
        self.assertEqual(self.rolls(), ["offered", "offered"])

    def test_long_messages_fill_a_chat_sooner(self):
        long = "word " * 90
        self.chat(*[long] * 13)
        self.assertEqual(self.rolls(), [])
        self.chat(*[long] * 2)
        self.assertEqual(self.rolls(), ["offered"])
        self.assertLessEqual(session.FULL + session.FULLER, handoff.ROOM)     # Offered twice before a handoff loses anything.
        self.assertLess(session.ROLL_AFTER, handoff.MOST)

    def test_reply_to_the_offer_does_not_reach_the_model(self):
        self.nearly_full()
        self.chat("25")
        asked = len(self.notes)
        screen, _ = self.chat("not yet")
        self.assertIn("carry on", screen)
        self.assertEqual((len(self.notes), self.rolls()[-1]), (asked, "not yet"))

    def test_chat_survives_ctrl_c_and_problems(self):
        for problem, said in ((KeyboardInterrupt(), "Stopped."), (session.thread.Busy("I'm busy."), "I'm busy.")):
            screen, _ = self.chat("hi", run=mock.Mock(side_effect=problem))
            self.assertIn(said, screen)
        screen, _ = self.chat(KeyboardInterrupt(), "still here?")
        self.assertIn("answer to still here?", screen)

    def test_hang_up_ends_the_chat(self):
        with self.assertRaises(request.HangUp):
            self.chat(request.HangUp())

    def test_commands_are_not_sent_to_the_model(self):
        run = mock.Mock()
        _, leave = self.chat("/leave", "/help", "/oops", "", EOFError(), run=run)
        run.assert_not_called()
        self.assertEqual(leave.call_count, 2)

    def test_half_written_line_is_skipped(self):
        self.chat("hi")
        with open(self.session.file, "a") as handle:
            handle.write('{"who": "you", "te')
        self.chat("again")
        self.assertEqual(len(self.session.history()), 8)
        lines = [line for line in itertools.islice(watch.follow(self.session.file), 8)]
        self.assertNotIn(None, lines)

    def test_names(self):
        for bad in ("", "how is my mac?", "../x", "Rental", "-x", "a.b", "a:b", "x" * 31):
            with self.subTest(bad=bad), self.assertRaises(session.SessionError):
                session.Session(self.home, bad)



class ChoicesTest(unittest.TestCase):
    def test_tab_offers_open_and_closed_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for number, name in enumerate(("homelab", "rental")):
                session.Session(home, name).create()
                os.utime(home / "sessions" / name / "chat.jsonl", (1766577600 + number, 1766577600 + number))
            with mock.patch.object(watch, "all_open", return_value=["rental"]), \
                    mock.patch.object(watch.shutil, "which", return_value="tmux"):
                self.assertEqual(watch.choices(home, "close"), ["rental:open now"])
                both = watch.choices(home, "resume")
            self.assertEqual(both[0], "rental:open now")
            self.assertRegex(both[1], "^homelab:closed, last used Dec 2[45]$")


if __name__ == "__main__":
    unittest.main()
