"""Changing a finished draft: which words ask for it, and what happens in the chat."""
import unittest

from mob.domain import draft, edit
from mob.harness import session
from tests import test_job
from tests.test_job import BETTER, BIG, CHECK, PLAN, ROUTE, TEXT, WRITE, problem

FINE = {"problems": []}
ONLY = {**PLAN, "slices": [WRITE, CHECK]}
SHORT = {"text": "Pick a short name first, and say it out loud.", "unknown": []}


class EditTest(test_job.JobTest):
    """The same chat with a scripted model as in test_job, but none of its tests."""

    def finish(self):
        self.chat([BIG, "go", "go"], ONLY, TEXT, FINE)

    def last(self):
        return [entry["text"] for entry in self.session.history() if entry["who"] == "mob"]

    def test_the_draft_is_changed_and_checked(self):
        self.finish()
        self.chat(["make it shorter"], SHORT, FINE)
        self.assertTrue(self.last()[-2].startswith(SHORT["text"]))
        self.assertIn("no serious problems", self.last()[-2])
        self.assertEqual(self.session.draft()["text"], SHORT["text"] + "\n")
        self.assertIn("Change the draft so far: make it shorter.", self.prompts[-2])
        self.assertIn(TEXT["text"], self.prompts[-2])
        self.assertIn(SHORT["text"], self.prompts[-1])                          # The Critic reads the new version.
        self.chat(["add a part about kittens"], BETTER, FINE)                   # And once more, on top of that.
        self.assertIn("- make it shorter\n- add a part about kittens", self.prompts[-2])

    def test_code_makes_sure_that_shorter_is_shorter(self):
        self.finish()
        longer = {"text": TEXT["text"] + " And then wait for a while.", "unknown": []}
        self.chat(["make it shorter"], longer, SHORT, FINE)
        self.assertIn("it must get shorter", self.prompts[-2])
        self.chat(["shorter"], longer, longer)
        self.assertIn("The draft is as it was", self.last()[-1])
        self.assertEqual(self.session.draft()["text"], SHORT["text"] + "\n")

    def test_a_serious_problem_still_sends_it_back(self):
        self.finish()
        self.chat(["add a tip"], BETTER, {"problems": [problem("That is false.")]}, SHORT, FINE)
        self.assertIn("That is false.", self.last()[-2])
        self.assertEqual(self.session.draft()["text"], SHORT["text"] + "\n")

    def test_another_topic_in_between(self):
        self.finish()
        own = {**ROUTE, "next": "answer", "checks": [], "answer": "Canberra."}
        self.chat(["capital of Australia?", "make it shorter"], own, own)       # "It" is the answer now, not the draft.
        self.assertEqual(self.results()[-1], "answered")
        self.assertEqual(self.session.draft()["text"], TEXT["text"] + "\n")
        self.chat(["make the guide shorter"], SHORT, FINE)
        self.assertEqual(self.session.draft()["text"], SHORT["text"] + "\n")

    def test_stopping_keeps_the_old_draft(self):
        self.finish()
        self.chat(["make it shorter"], KeyboardInterrupt())
        self.assertIn("The draft is as it was", self.last()[-1])
        self.assertEqual(self.session.draft()["text"], TEXT["text"] + "\n")

    def test_without_a_draft_it_is_a_normal_question(self):
        own = {**ROUTE, "next": "answer", "checks": [], "answer": "What should I shorten?"}
        self.assertIn("What should I shorten?", self.chat(["make it shorter"], own))


for name in dir(test_job.JobTest):
    if name.startswith("test_"):
        setattr(EditTest, name, None)


class WordsTest(unittest.TestCase):
    def test_what_counts_as_a_change(self):
        for reply, fresh, wanted in (
                ("make it shorter", True, True), ("make it shorter", False, False), ("shorter please", True, True),
                ("make the guide shorter", False, True), ("Can you add a part about kittens?", True, True),
                ("rewrite it for beginners", True, True), ("remove the section about Docker", True, True),
                ("delete the last paragraph", True, True), ("use a friendlier tone", True, True),
                ("delete my downloads folder", True, False), ("fix my NAS", True, False), ("update macOS", True, False),
                ("make a guide to dogs", True, False), ("write a guide to dogs", True, False),
                ("how much disk space is left?", True, False), ("what does step 2 mean?", True, False),
                ("thanks", True, False), ("save it", True, False)):
            with self.subTest(reply=reply, fresh=fresh):
                self.assertEqual(edit.wanted(reply, fresh), wanted)

    def test_a_new_tone_touches_every_sentence(self):
        self.assertIn("every sentence", edit.order("rewrite it for beginners"))
        for change in ("rewrite the last paragraph", "add a tip", "make it shorter"):
            self.assertIn("Keep everything else as it is", edit.order(change))

    def test_a_draft_that_did_not_change_is_refused(self):
        self.assertTrue(edit.check("add a tip", "Same text.", "Same  text."))
        self.assertEqual(edit.check("add a tip", "Same text.", "Same text. A tip."), [])
        self.assertNotIn(draft.ADDING, draft.CHANGE_TASK)       # A change replaces the draft, it doesn't add to it.
        self.assertTrue(edit.check("rewrite it for kids", "Same text.", "Same text.\n\nFun text!"))      # Old and new together.


if __name__ == "__main__":
    unittest.main()
