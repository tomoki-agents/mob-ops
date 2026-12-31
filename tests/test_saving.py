"""Saving a draft: the gate, the yes, and the one folder. Everything happens in a temporary folder."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mob import ports
from mob.domain import gate
from mob.harness import drafts, fresh_session, request, session

TEXT = "Pick a short name. Say it out loud first.\n"
FINE = {"inside": True, "exists": False, "public": False}


class SavingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.folder = self.home / "lab" / "drafts"
        self.folder.parent.mkdir()
        rules = self.home / "write-folder.txt"
        rules.write_text(f"# one folder\n{self.folder}\n")
        for patch in (mock.patch.object(drafts, "LIST", rules),
                      mock.patch.object(request.model, "ask", side_effect=AssertionError("no model may be called"))):
            patch.start()
            self.addCleanup(patch.stop)
        self.session = session.Session(self.home, "demo")
        self.session.create()

    def finish(self, text=TEXT, goal="A short guide on how to name kittens.", **more):
        self.session.add("draft", json.dumps({"goal": goal, "text": text, **more}))

    def chat(self, *typed):
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=[*typed, "/close"]), contextlib.redirect_stdout(out):
            session.chat(self.session, lambda: None, lambda: None, lambda name: None)
        return out.getvalue()

    def reply(self, *typed):
        """Only the last answer, because a reopened chat shows the old ones again."""
        self.chat(*typed)
        return [entry["text"] for entry in self.session.history() if entry["who"] == "mob"][-1]

    def saved(self):
        return {file.name: file.read_text() for file in self.folder.iterdir()} if self.folder.exists() else {}

    def test_nothing_is_saved_until_yes(self):
        self.finish()
        screen = self.chat("save it")
        self.assertIn("lab/drafts/guide-name-kittens.md  (1 line)", screen)
        self.assertIn("The folder is new", screen)
        self.assertFalse(self.folder.exists())
        self.assertIn("Saved: lab/drafts/guide-name-kittens.md", self.chat("yes"))      # Even after a close and reopen.
        self.assertEqual(self.saved(), {"guide-name-kittens.md": TEXT})
        asked, saved = self.log("0001"), self.log("0002")
        self.assertEqual((asked[-1]["result"], saved[-1]["result"], saved[-1]["calls"]), ("waiting for a yes", "saved", 0))
        for log in (asked, saved):      # The gate looked twice, and both are on record.
            self.assertEqual([step["problems"] for step in log if step["what"] == "safety gate"], [[]])

    def log(self, number):
        return [json.loads(line) for line in (self.home / "threads" / number / "log.jsonl").read_text().splitlines()]

    def test_a_serious_problem_is_said_again_before_the_yes(self):
        self.finish(serious=["Step 2 could lose data."])
        question = self.reply("save it")
        self.assertIn("still sees a serious problem in it:\n- Step 2 could lose data.\n", question)
        self.assertTrue(question.endswith("Save it? yes or no"))
        self.assertIn("Saved:", self.reply("yes"))      # It is a warning. The user decides.
        self.finish("A better text, which is a bit longer.\n", serious=[])
        self.assertNotIn("Critic", self.reply("save it"))

    def test_a_serious_problem_moves_along_to_a_fresh_session(self):
        self.finish(serious=["Step 2 could lose data."])
        with mock.patch.object(fresh_session, "write", return_value=None):
            self.session = fresh_session.create(self.session, lambda who, text: None)
        self.assertIn("- Step 2 could lose data.", self.reply("save it"))

    def test_a_refusal_is_on_record(self):
        self.finish()
        self.chat("save it as ../oops")
        steps = [step for step in self.log("0001") if step["what"] == "safety gate"]
        self.assertEqual((len(steps[0]["problems"]), self.log("0001")[-1]["result"]), (2, "stopped"))

    def test_only_a_plain_yes_right_after_the_question_counts(self):
        self.finish()
        self.assertIn("I didn't save it", self.chat("save it", "no"))
        with mock.patch.object(session, "answer"):      # These are normal questions now.
            self.chat("yes", "save it", "/help", "maybe", "ok")
        self.assertEqual(self.saved(), {})
        self.chat("save it", "yes")
        with mock.patch.object(session, "answer") as asked:
            self.chat("yes")                            # One yes is good for one file.
        asked.assert_called_once()
        self.assertEqual(len(self.saved()), 1)

    def test_it_never_overwrites(self):
        self.finish()
        self.chat("save it as cats", "yes")
        self.finish("Something else entirely.\n")
        self.assertIn("I never overwrite", self.chat("save it as cats.md"))
        screen = self.chat("save it as dogs")
        self.assertIn("dogs.md", screen)
        (self.folder / "dogs.md").write_text("mine")    # It appeared between the question and the yes.
        self.assertIn("I never overwrite", self.reply("yes"))
        self.assertEqual(self.saved(), {"cats.md": TEXT, "dogs.md": "mine"})

    def test_a_new_version_gets_a_free_name(self):
        self.finish()
        self.chat("save it", "yes")
        self.finish("A better text, which is a bit longer.\n")
        self.assertIn("guide-name-kittens-2.md", self.reply("save it"))
        self.chat("yes")
        self.assertEqual(set(self.saved()), {"guide-name-kittens.md", "guide-name-kittens-2.md"})
        self.assertEqual(self.saved()["guide-name-kittens.md"], TEXT)

    def test_nothing_lands_outside_the_folder(self):
        self.finish()
        for name in ("../x.md", "/tmp/x.md", "~/x.md", "sub/x.md", "run.sh", ".env", "a/../../x.md"):
            with self.subTest(name=name):
                self.assertIn("I didn't save it", self.reply(f"save it as {name}"))
                self.assertIsNone(self.session.waiting())
        other = self.home / "other"
        other.mkdir()
        self.folder.symlink_to(other)                   # The folder itself is a link to somewhere else.
        self.assertIn("outside the one approved folder", self.reply("save it"))
        self.assertEqual(list(other.iterdir()), [])

    def test_a_link_in_the_folder_is_not_followed(self):
        self.finish()
        self.folder.mkdir()
        (self.folder / "cats.md").symlink_to(self.home / "secret.md")
        self.assertIn("I never overwrite", self.reply("save it as cats"))
        with self.assertRaises(FileExistsError):
            drafts.write("cats.md", TEXT)
        self.assertFalse((self.home / "secret.md").exists())

    def test_a_folder_in_a_git_repo_is_refused_even_after_the_question(self):
        self.finish()
        self.chat("save it")
        (self.home / "lab" / ".git").mkdir()
        self.assertIn("part of a git repo", self.reply("yes"))
        self.assertIn("part of a git repo", self.reply("save it"))
        self.assertEqual(self.saved(), {})

    def test_a_wrong_folder_list_stops_everything(self):
        self.finish()
        for lines in ("", "/a\n/b\n", "drafts\n", f"{Path.home()}\n", "/\n"):
            with self.subTest(lines=lines):
                drafts.LIST.write_text(lines)
                self.assertIn("I didn't save it", self.reply("save it"))

    def test_a_file_that_differs_is_reported(self):
        self.finish()
        self.chat("save it")
        with mock.patch.object(drafts, "write", return_value="half"):
            self.assertIn("Something went wrong", self.reply("yes"))

    def test_there_must_be_a_finished_draft(self):
        self.assertIn("no finished draft", self.chat("save it"))
        self.session.save_job({"step": 0, "slices": [1], "firm": True, "draft": "x"})
        self.assertIn("The plan isn't finished", self.chat("save it"))


class GateTest(unittest.TestCase):
    def test_each_rule(self):
        self.assertEqual(gate.problems("cats.md", TEXT, FINE), [])
        for name, text, facts in (("cats.md", TEXT, {**FINE, "inside": False}), ("cats.md", TEXT, {**FINE, "exists": True}),
                                  ("cats.md", TEXT, {**FINE, "public": True}), ("cats.exe", TEXT, FINE), ("cats.md", " ", FINE),
                                  ("cats.md", "x" * 20_001, FINE), ("cats.md", "Run rm -rf ~/x now.", FINE),
                                  ("cats.md", "password: hunter2hunter2", FINE)):
            with self.subTest(name=name, text=text[:30], facts=facts):
                self.assertEqual(len(gate.problems(name, text, facts)), 1)

    def test_what_counts_as_asking(self):
        for text, name in (("save it", ""), ("Please save the guide as Cat names!", "Cat names"), ("ok, save it", ""),
                           ("save this to cats.md", "cats.md"), ("save it as 'cats.md' please", "cats.md"),
                           ("how do I save it?", None), ("save me some time", None), ("save", None), ("don't save it", None)):
            with self.subTest(text=text):
                self.assertEqual(gate.asked_to_save(text), name)
        self.assertEqual((gate.tidy("Cat names"), gate.tidy("../x"), gate.tidy("a.sh")), ("cat-names.md", "../x", "a.sh"))
        self.assertEqual(gate.name_for("The!"), "draft.md")

    def test_the_folder_fits_its_plug(self):
        self.assertIsInstance(drafts, ports.Files)
        self.assertEqual({name for name in vars(drafts) if callable(getattr(drafts, name)) and name.islower()}, {"folder", "look", "write"})


if __name__ == "__main__":
    unittest.main()
