"""Handoff tests with a scripted stand-in for the model. No model server is used."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.harness import fresh_session, model, request, session, thread  # noqa: E402

DRAFT = {"doing": "Checking if 300 GB of photos will fit.", "wants": ["Import 300 GB of photos"],
         "known": ["882 GB is free."], "open": ["Why it is slow."], "next": "Check the disk again."}


class HandoffTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.old = session.Session(self.home, "rental")
        self.old.create()
        for number in range(1, 5):
            folder = self.home / "threads" / f"{number:04d}"
            folder.mkdir(parents=True)
            facts = {"disk": {"reading": f"{880 + number} GB free", "status": "ok"}} if number < 4 else \
                {"memory": {"reading": "92% free", "status": "ok"}}
            (folder / "facts.json").write_text(json.dumps(facts))
            self.old.add("you", "I want to import 300 GB of photos" if number == 1 else f"question {number}")
            self.old.add("thread", folder.name)
            self.old.add("memory", f"Asked: thing {number} Answer: 882 GB free")
        self.old.add("mob", "OFFER-TEXT")
        self.old.add("roll", "offered")
        self.prompts = []

    def hand_off(self, *answers, source=None):
        script = list(answers)

        def ask(prompt, form):
            self.prompts.append(prompt)
            answer = script.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return json.dumps(answer), 100, 10
        stand_in = mock.MagicMock(side_effect=ask)
        stand_in.__exit__.return_value = False
        with mock.patch.object(request, "start_then_ask", lambda: stand_in):
            new = fresh_session.create(source or self.old, lambda who, text: None)
        self.assertEqual(script, [])
        return new

    def test_new_session_has_the_context(self):
        new = self.hand_off(DRAFT)
        self.assertEqual(new.name, "rental-2")
        text = new.handoff()
        for part in ("300 GB of photos", "882 GB is free", "Why it is slow", "Check the disk again",
                     "Disk: 883 GB free [ok]", "Memory: 92% free [ok]", 'session "rental"'):
            self.assertIn(part, text)
        self.assertNotIn("881 GB", text)                             # only the newest reading
        self.assertEqual(new.memories(), self.old.memories())        # follow-ups still work
        self.assertIn("300 GB of photos", new.note())                # and the Navigator is told
        self.assertIn("Most recent: Asked: thing 4", new.note())
        self.assertFalse(new.time_to_roll())

    def test_model_gets_the_whole_chat_but_not_the_offers(self):
        self.hand_off(DRAFT)
        self.assertIn("User: I want to import 300 GB", self.prompts[0])
        self.assertIn("thing 1", self.prompts[0])
        self.assertNotIn("OFFER-TEXT", self.prompts[0])

    def test_invented_number_is_refused(self):
        bad = {**DRAFT, "known": ["You have 999 GB free."]}
        self.assertNotIn("999", self.hand_off(bad, DRAFT).handoff())
        self.assertIn("not in the chat: 999", self.prompts[1])

    def test_plain_handoff_when_the_model_cannot_be_trusted(self):
        bad = {**DRAFT, "known": ["You have 999 GB free."]}
        for answers in ((bad, bad), ({"nonsense": 1},), ({**DRAFT, "open": ["x"] * 6},)):
            text = self.hand_off(*answers).handoff()
            self.assertIn("I want to import 300 GB of photos", text)
            self.assertIn("Disk: 883 GB free", text)
            self.assertNotIn("999", text)

    def test_empty_next_step_is_replaced(self):
        self.assertIn("**Next step:** Nothing planned.", self.hand_off({**DRAFT, "next": "[]"}).handoff())

    def talk(self, new, *typed, drafts=()):
        """Type into the new session. Returns what was sent on as ordinary questions."""
        questions, script = [], list(drafts)

        def write(source, given, show, why):
            self.prompts.append(given)
            answer = script.pop(0)
            if isinstance(answer, BaseException):
                raise answer
            return answer

        def run(home, question, show, started, note):
            questions.append(question)
            self.note = note
            return "done", mock.Mock(memory="Asked: something", job=None)
        with mock.patch("builtins.input", side_effect=[*typed, "/close"]), mock.patch.object(request, "run", run), \
                mock.patch.object(fresh_session, "write", write), contextlib.redirect_stdout(io.StringIO()) as out:
            session.chat(new, None, lambda: None, None)
        self.screen = out.getvalue()
        return questions

    def test_plan_is_short_and_go_runs_the_next_step(self):
        new = self.hand_off(DRAFT)
        self.assertEqual(self.talk(new), [])                      # nothing happens until the user replies
        self.assertIn("Is this right? Say go to start, or re-plan", self.screen)
        self.assertLess(len(self.screen.split()), 80)
        self.assertEqual(self.talk(new, "go"), ["Check the disk again."])
        self.assertEqual(self.talk(new, "go"), ["go"])            # the plan is settled, so this is ordinary text

    def test_replan_saves_the_correction_and_asks_again(self):
        fixed = {**DRAFT, "doing": "Checking if 500 GB of video will fit."}
        for typed in (("re-plan", "it's 500 GB of video"), ("no, it's 500 GB of video",), ("replan: it's 500 GB of video",)):
            with self.subTest(typed=typed):
                new = self.hand_off(DRAFT)
                self.assertEqual(self.talk(new, *typed, drafts=[fixed]), [])
                self.assertIn("500 GB of video will fit", self.screen)
                self.assertIn("- it's 500 GB of video", new.handoff())
                self.assertEqual(new.waiting(), ("plan", "check"))

    def test_correction_survives_a_bad_rewrite_and_a_failure(self):
        new = self.hand_off(DRAFT)
        self.talk(new, "no, it's Friday", drafts=[None])
        self.assertIn("- it's Friday", new.handoff())
        self.assertIn("300 GB of photos will fit", new.handoff())
        before = new.handoff()
        self.talk(new, "no, Sunday", drafts=[model.ModelError("No model.")])
        self.assertEqual((new.handoff(), new.waiting()), (before, ("plan", "change")))

    def test_an_ordinary_question_skips_the_plan_check(self):
        new = self.hand_off(DRAFT)
        self.assertEqual(self.talk(new, "how is my memory?", "nothing else"), ["how is my memory?", "nothing else"])
        self.assertIn("300 GB", self.note)

    def test_go_without_a_next_step_asks(self):
        for draft in ({**DRAFT, "next": ""}, {"nonsense": 1}):
            self.assertEqual(self.talk(self.hand_off(draft), "go"), [])
            self.assertIn("What would you like to look at first?", self.screen)

    def test_second_handoff_builds_on_the_first(self):
        second = self.hand_off(DRAFT)
        third = self.hand_off(DRAFT, source=second)
        self.assertEqual(third.name, "rental-3")
        self.assertIn("Handoff: rental to rental-2", self.prompts[1])

    def test_names(self):
        def after(name):
            return fresh_session.next_name(session.Session(self.home, name))
        session.Session(self.home, "rental-2").create()
        self.assertEqual([after("rental"), after("unit-4"), after("x" * 30)], ["rental-3", "unit-4-2", "x" * 28 + "-2"])

    def reply_go(self, create):
        move = mock.Mock()
        with mock.patch.object(fresh_session, "create", create), contextlib.redirect_stdout(io.StringIO()):
            session.reply_to_offer(self.old, "go", move)
        return move

    def test_go_moves_to_the_new_session(self):
        move = self.reply_go(mock.Mock(return_value=mock.Mock(**{"name": "x"}, spec=["name"])))
        self.assertEqual(move.call_count, 1)

    def type_roll(self, source, create, *more):
        """Type /roll in a chat. Returns the names it moved to."""
        moved = []
        with mock.patch("builtins.input", side_effect=["/roll", *more, "/close"]), \
                mock.patch.object(fresh_session, "create", create), contextlib.redirect_stdout(io.StringIO()) as out:
            session.chat(source, None, lambda: None, moved.append)
        self.screen = out.getvalue()
        return moved

    def test_roll_works_without_an_offer(self):
        self.old.add("roll", "not yet")
        new = self.hand_off(DRAFT)
        create = mock.Mock(return_value=new)
        self.assertEqual(self.type_roll(self.old, create), ["rental-2"])
        self.assertEqual(create.call_count, 1)
        self.assertTrue(self.old.exists())

    def test_roll_with_nothing_to_hand_over(self):
        new = self.hand_off(DRAFT)                                # it has a plan, but no requests yet
        create = mock.Mock()
        self.assertEqual(self.type_roll(new, create), [])
        create.assert_not_called()
        self.assertIn("nothing to hand over yet", self.screen)
        self.assertEqual(new.waiting(), ("plan", "check"))        # the plan is still waiting for a reply

    def test_roll_can_be_tried_again(self):
        create = mock.Mock(side_effect=[model.ModelError("No model."), self.hand_off(DRAFT)])
        self.assertEqual(self.type_roll(self.old, create, "/roll"), ["rental-2"])
        self.assertIn("Type /roll to try again", self.screen)

    def test_failure_stays_here_and_can_be_retried(self):
        for problem in (model.ModelError("No model."), thread.Busy("Busy."), KeyboardInterrupt()):
            move = self.reply_go(mock.Mock(side_effect=problem))
            move.assert_not_called()
            self.assertTrue(self.old.offer_is_open())


if __name__ == "__main__":
    unittest.main()
