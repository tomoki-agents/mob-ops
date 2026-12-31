"""The explain skill, with a scripted stand-in for the model."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.domain import chat, pages  # noqa: E402
from mob.harness import request, stats, thread, watch  # noqa: E402
from skills.explain import skill  # noqa: E402

PLAN = {"meaning": "Explain it.", "same": False, "next": "explain", "checks": ["guardrails"], "more": [], "cannot": "", "answer": ""}
DRAFT = {"covered": True, "bluf": "Strict rules for every agent.", "points": ["Money is read twice.", "Limits hold."],
         "steps": ["It goes wrong", "It is blocked", "You are told"]}
PAGE = "# Rules\n\nAt most 3 tries.\n\n```text\n# not a heading\n```\n\n## Always\n"


def verdicts(count, wrong=0):
    return {"verdicts": [{"line": n, "supported": n != wrong, "reason": ""} for n in range(1, count + 1)]}


class ExplainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "threads").mkdir()

    def ask(self, *answers, read=lambda name: PAGE):
        script, self.prompts = list(answers), []

        def model(prompt, form):
            self.prompts.append(prompt)
            return json.dumps(script.pop(0)), 10, 1
        self.mob = request.mob(thread.Thread(self.home / "threads", self.home / "reports"), model, skills={"explain": skill})
        with mock.patch.object(skill, "read", read):
            message = self.mob.run("explain the rules")
        self.assertEqual(script, [])
        return message

    def result(self):
        return stats.read(self.mob.thread.path)

    def test_bluf_first_then_short_version_then_steps(self):
        self.assertEqual(self.ask(PLAN, DRAFT, verdicts(6)), """Strict rules for every agent.

Short version:
- Money is read twice.
- Limits hold.

How it works:
1. It goes wrong
2. It is blocked
3. You are told

There's a diagram of this in report 0001.""")
        report = (self.home / "reports" / "0001.md").read_text()
        self.assertIn('```mermaid\nflowchart TD\n    s1["It goes wrong"]', report)
        self.assertIn("    s2 --> s3\n```", report)
        numbers = self.result()
        self.assertEqual((numbers["result"], numbers["skill"], numbers["checks"]), ("checked", "explain", ["guardrails"]))

    def test_no_diagram_without_steps(self):
        message = self.ask(PLAN, {**DRAFT, "steps": []}, verdicts(3))
        self.assertNotIn("diagram", message)
        self.assertNotIn("mermaid", (self.home / "reports" / "0001.md").read_text())

    def test_mistakes_are_sent_back_and_two_give_the_headings(self):
        invented = {**DRAFT, "bluf": "There are 99 rules."}
        message = self.ask(PLAN, invented, DRAFT, verdicts(6, wrong=2))
        self.assertIn("not in the page: 99", self.prompts[2])
        self.assertTrue(message.endswith("here is a plain outline.\n\n- Rules\n- Always"))
        self.assertEqual(self.result()["result"], "outline only")

    def test_a_page_that_does_not_cover_it_becomes_a_normal_question(self):
        message = self.ask(PLAN, {"covered": False, "bluf": "", "points": [], "steps": []},
                           {"next": "answer", "answer": "It is a kind of model."})
        self.assertEqual(message, f"It is a kind of model.\n\n{chat.NOT_CHECKED}")
        self.assertEqual(self.result()["result"], "answered")
        self.assertFalse((self.home / "reports").exists())

    def test_shape_of_a_draft(self):
        for change, problem in (({"points": ["one"]}, "2 to 5 points"), ({"steps": ["a", "b"]}, "3 to 7 steps"),
                                ({"bluf": " "}, "no line empty")):
            self.assertIn(problem, pages.check({**DRAFT, **change}, PAGE)[0])
        self.assertEqual(pages.check(DRAFT, PAGE), [])

    def test_steps_cannot_break_the_diagram(self):
        drawn = pages.diagram(['"] --> x["', "```\n# hi", "click s1 <script>"])
        self.assertEqual(drawn.count('"'), 6)
        self.assertEqual(drawn.count("```"), 2)
        self.assertNotIn("<", drawn)

    def test_only_listed_pages_can_be_opened(self):
        for name, file in skill.PAGES.items():
            with self.subTest(name=name):
                self.assertTrue(skill.read(name))
                self.assertFalse(file.startswith(("sessions", "threads", "reports", ".")))
        for name in ("sessions", "../secret", "CLAUDE.md"):
            with self.assertRaises(KeyError):
                skill.read(name)
        self.assertIn("outside its job", self.ask({**PLAN, "checks": ["threads"]}))

    def test_links_and_long_pages_are_refused(self):
        (self.home / "real.md").write_text("private")
        (self.home / "link.md").symlink_to(self.home / "real.md")
        (self.home / "long.md").write_text("x" * (skill.MOST + 1))
        with mock.patch.object(skill, "ROOT", self.home.resolve()), \
                mock.patch.object(skill, "PAGES", {"link": "link.md", "long": "long.md"}):
            with self.assertRaisesRegex(OSError, "link to somewhere else"):
                skill.read("link")
            with self.assertRaisesRegex(OSError, "too long"):
                skill.read("long")

    def test_a_page_that_cannot_be_opened_stops_cleanly(self):
        message = self.ask(PLAN, read=mock.Mock(side_effect=OSError("it is gone")))
        self.assertEqual(message, "I couldn't read that: it is gone. Nothing was changed.")

    def test_the_panes_can_show_it(self):
        self.ask(PLAN, DRAFT, verdicts(6))
        steps = [json.loads(line) for line in (self.mob.thread.path / "log.jsonl").read_text().splitlines()]
        shown = [text for step in steps if step["who"] == "scout" for text, _ in watch.describe(step)]
        self.assertIn("  opened the guardrails page", shown)
        self.assertIn('"Strict rules for every agent."', shown)


if __name__ == "__main__":
    unittest.main()
