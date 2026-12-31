"""Coach numbers, on made-up requests in a temporary folder. No model."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.engine import stats  # noqa: E402
from mob.terminal import coach  # noqa: E402

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


class CoachTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def request(self, number, result, tokens, refused=0, time="2026-12-20T12:00:00Z"):
        folder = self.home / "threads" / number
        folder.mkdir(parents=True)
        steps = [{"who": "user", "what": "asked", "text": "SECRET"},
                 {"who": "navigator", "what": "model call", "output": "SECRET", "tokens_in": tokens, "tokens_out": 0}]
        steps += [{"who": "code", "what": "draft refused"}] * refused
        steps += [{"who": "code", "what": "finished", "result": result}] if result else []
        (folder / "log.jsonl").write_text("".join(json.dumps({"time": time, **step}) + "\n" for step in steps))
        return folder

    def files(self):
        return {path: path.read_bytes() for path in self.home.rglob("*") if path.is_file()}

    def worst(self, text):
        return [line[2:6] for line in text.split("Worst first:\n")[1].split("\n")]

    def test_totals_and_worst_and_nothing_is_changed(self):
        self.request("0001", "checked", 3000)
        self.request("0002", "checked", 1000)
        self.request("0003", "checked", 1500, refused=1)
        self.request("0004", "blocked", 500)
        before = self.files()
        text = coach.report(self.home, NOW)
        self.assertEqual(text, """4 requests since Dec 20

- Checked answers: 3
- Blocked: 1

Tokens: 6,000 in all, or 2,000 for each answer

Worst first:
- 0004, Dec 20: an agent stepped outside its job (500 tokens)
- 0003, Dec 20: a draft was refused, so it tried again (1,500 tokens)
- 0001, Dec 20: nothing went wrong, it just used the most tokens (3,000 tokens)""")
        self.assertEqual(self.files(), before)

    def test_answers_from_memory_are_answers_too(self):
        self.request("0001", "checked", 1500)
        self.request("0002", "answered", 500)
        text = coach.report(self.home, NOW)
        self.assertIn("- Answered from memory: 1", text)
        self.assertIn("or 1,000 for each answer", text)

    def test_requests_that_were_cleaned_up_still_count(self):
        old = self.request("0001", "stopped", 700, time="2026-12-01T12:00:00Z")
        stats.keep(self.home, [old])
        text = coach.report(self.home, NOW)                       # saved and still there: counted once
        self.assertIn("1 request since Dec 1\n", text)
        (old / "log.jsonl").unlink()
        old.rmdir()
        self.request("0001", "checked", 900)                      # the number is used again
        text = coach.report(self.home, NOW)
        self.assertIn("2 requests since Dec 1\n", text)
        self.assertIn("Tokens: 1,600 in all, or 1,600 for", text)

    def test_a_running_request_is_left_out_but_a_crash_is_not(self):
        self.request("0001", None, 100, time="2026-12-30T11:58:00Z")
        self.assertIn("no past requests", coach.report(self.home, NOW))
        self.request("0002", None, 100)
        text = coach.report(self.home, NOW)
        self.assertEqual(self.worst(text), ["0002"])
        self.assertIn("it never finished", text)

    def test_stopping_it_yourself_is_not_a_problem(self):
        self.request("0001", "stopped by user", 10)
        self.request("0002", "numbers only", 5)
        self.assertEqual(self.worst(coach.report(self.home, NOW)), ["0002", "0001"])

    def test_nothing_there_yet(self):
        self.assertIn("no past requests", coach.report(self.home, NOW))
        self.assertEqual(self.files(), {})


if __name__ == "__main__":
    unittest.main()
