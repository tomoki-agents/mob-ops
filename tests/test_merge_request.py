"""The merge-request skill, on a made-up git repo in a temporary folder. No model."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.engine import loop, thread  # noqa: E402
from mob.terminal import watch  # noqa: E402
from skills.merge_request import skill, writer  # noqa: E402

PLAN = {"meaning": "Write it.", "same": False, "next": "merge-request", "checks": [], "cannot": "", "answer": ""}
DRAFT = {"title": "feat: say hello", "background": "Nobody was greeted.", "scenario": "Saying hello",
         "given": "the program is installed", "when": "I run hello", "then": "it greets me", "and_also": "it stops"}


class MergeRequestTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "threads").mkdir()
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit("chore: start", "old line\n")
        self.git("switch", "-q", "-c", "work")
        patch = mock.patch.object(skill, "ROOT", self.repo)
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, *command):
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                               *command], cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def commit(self, message, text):
        (self.repo / "file.txt").write_text(text)
        self.git("add", ".")
        self.git("commit", "-q", "-m", message)

    def ask(self, *answers):
        script, self.prompts = list(answers), []

        def model(prompt, form):
            self.prompts.append(prompt)
            return json.dumps(script.pop(0)), 10, 1
        self.mob = loop.Mob(thread.Thread(self.home / "threads"), self.home / "reports", model,
                            skills={"merge-request": skill})
        message = self.mob.run("write the merge request")
        self.assertEqual(script, [])
        return message

    def verdicts(self, wrong=0):
        return {"verdicts": [{"line": n, "supported": n != wrong, "reason": ""} for n in range(1, 8)]}

    def test_title_background_and_gherkin(self):
        self.commit("feat: say hello", "hello\n")
        before = self.git("log", "--all", "--format=%H"), self.git("status", "--porcelain")
        self.assertEqual(self.ask(PLAN, DRAFT, self.verdicts()), """feat: say hello

**Background:** Nobody was greeted.

```gherkin
Scenario: Saying hello
  Given the program is installed
  When I run hello
  Then it greets me
  And it stops
```

Commits: all follow the conventional style.""")
        self.assertIn("+hello", self.prompts[1])
        self.assertNotIn("chore: start", self.prompts[1])                # main's own commits are left out
        self.assertEqual((self.git("log", "--all", "--format=%H"), self.git("status", "--porcelain")), before)
        steps = [json.loads(line) for line in (self.mob.thread.path / "log.jsonl").read_text().splitlines()]
        shown = [text for step in steps if step["who"] == "scout" for text, _ in watch.describe(step)]
        self.assertIn("  title: feat: say hello", shown)

    def test_a_commit_without_a_conventional_message_is_listed(self):
        self.commit("feat: say hello", "hello\n")
        self.commit("Fixed stuff", "hello you\n")
        message = self.ask(PLAN, DRAFT, self.verdicts())
        self.assertTrue(message.endswith('such as "fix: ...":\n- Fixed stuff'))

    def test_two_bad_drafts_give_the_commits(self):
        self.commit("feat: say hello", "hello\n")
        message = self.ask(PLAN, {**DRAFT, "title": "Say hello"}, DRAFT, self.verdicts(wrong=2))
        self.assertIn('must look like "feat:', self.prompts[2])
        self.assertIn("Commits on this branch:\n- feat: say hello", message)

    def test_nothing_to_describe(self):
        self.assertEqual(self.ask(PLAN), "I couldn't read that: this branch has no commits that main doesn't have. "
                                         "Nothing was changed.")

    def test_a_big_change_is_cut(self):
        self.commit("feat: add a lot", "line\n" * skill.MOST)
        self.assertLess(len(skill.read("branch")), skill.MOST + 1000)

    def test_git_cannot_be_made_to_run_another_program(self):
        ran = self.home / "ran"
        self.git("config", "diff.external", f"touch {ran}")
        self.commit("feat: say hello", "hello\n")
        self.assertIn("+hello", skill.read("branch"))
        self.assertFalse(ran.exists())


class RulesTest(unittest.TestCase):
    def test_conventional_messages(self):
        for good in ("feat: add x", "fix(chat): stop y", "refactor!: drop z", "docs: say w"):
            self.assertTrue(writer.CONVENTIONAL.fullmatch(good), good)
        for bad in ("Add x", "feat add x", "Feat: add x", "feat:add x", "feature: add x", "feat: "):
            self.assertFalse(writer.CONVENTIONAL.fullmatch(bad), bad)

    def test_house_rules(self):
        self.assertEqual(writer.check(DRAFT, "source"), [])
        for change, problem in (({"title": "Hello"}, "title must look like"), ({"given": ""}, "fill in: given"),
                                ({"then": "one\ntwo"}, "on one line"), ({"given": "Given a thing"}, "leave out the first"),
                                ({"when": "the user runs it"}, 'starts with "I"'), ({"then": "I see 42"}, "not in the branch: 42")):
            with self.subTest(change=change):
                self.assertIn(problem, " ".join(writer.check({**DRAFT, **change}, "source")))

    def test_gherkin_is_never_longer_than_five_lines(self):
        self.assertEqual(len(writer.gherkin(DRAFT)), 5)
        self.assertEqual(len(writer.gherkin({**DRAFT, "and_also": ""})), 4)


if __name__ == "__main__":
    unittest.main()
