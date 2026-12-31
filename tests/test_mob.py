"""Mob loop tests with a scripted stand-in for the model. No model server is used."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.domain import chat, readings, routing  # noqa: E402
from mob.harness import thread  # noqa: E402
from mob.harness.request import mob as plug_in  # noqa: E402
from mob.orchestration import loop  # noqa: E402
from skills.mac_checkup import skill as checkup  # noqa: E402

FACTS = {"disk": {"reading": "874 GB free of 995 GB (88% free)", "status": "ok"},
         "memory": {"reading": "94% free of 64 GB", "status": "ok"},
         "uptime": {"reading": "on for 2 days and 3 hours", "status": "ok"}}
PLAN = {"meaning": "How is my disk?", "same": False, "next": "mac-checkup", "checks": ["disk"], "cannot": "", "answer": ""}


def itself(answer, kind="answer"):
    return {"meaning": "", "same": False, "next": kind, "checks": [], "cannot": "", "answer": answer}


GOOD = {"headline": "Your disk is fine.", "lines": [{"check": "disk", "text": "You have 874 GB free."}], "missing": ""}
BAD = {**GOOD, "lines": [{"check": "disk", "text": "You have 900 GB free."}]}


def verdicts(*supported):
    return {"verdicts": [{"line": n, "supported": ok, "reason": "" if ok else "wrong mood"}
                         for n, ok in enumerate(supported, 1)]}


class MobTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "threads").mkdir()
        self.prompts = []
        patch = mock.patch.object(checkup, "look", return_value=FACTS)
        patch.start()
        self.addCleanup(patch.stop)

    def run_mob(self, *answers, request="why is my disk like this?", note=""):
        script = list(answers)

        def ask(prompt, form):
            self.prompts.append(prompt)
            answer = script.pop(0)
            return answer if isinstance(answer, str) else json.dumps(answer), 100, 10
        self.mob = plug_in(thread.Thread(self.home / "threads", self.home / "reports"), ask)
        message = self.mob.run(request, note)
        self.assertEqual(script, [], "some scripted answers were not used")
        return message

    def log(self):
        return [json.loads(line) for line in (self.mob.thread.path / "log.jsonl").read_text().splitlines()]

    def result(self):
        return self.log()[-1]["result"]

    def test_good_run_uses_three_calls_and_saves_everything(self):
        message = self.run_mob(PLAN, GOOD, verdicts(True, True))
        self.assertEqual(message, "Your disk is fine.\n\n- Disk: You have 874 GB free.")
        self.assertEqual((self.result(), self.mob.calls, self.mob.tokens), ("checked", 3, 330))
        self.assertIn("874 GB", (self.home / "reports" / "0001.md").read_text())
        self.assertEqual({p.name for p in self.mob.thread.path.iterdir()}, {"log.jsonl", "facts.json", "note.md"})
        calls = [step for step in self.log() if step["what"] == "model call"]
        self.assertEqual([step["who"] for step in calls], ["navigator", "scout", "critic"])
        for step in calls:
            self.assertLessEqual({"prompt", "output", "tokens_in", "tokens_out", "seconds", "instructions"}, set(step))

    def test_a_simple_fact_comes_straight_from_code(self):
        message = self.run_mob(PLAN, request="how is my disk?")
        self.assertEqual(message, "Disk: 874 GB free of 995 GB (88% free). Looks fine.")
        self.assertEqual((self.result(), self.mob.calls), ("checked", 1))
        self.assertIn("874 GB", (self.home / "reports" / "0001.md").read_text())
        self.assertEqual(self.mob.memory, f"Asked: how is my disk? Looked at: disk. Answer: Looks fine.")

    def test_a_follow_up_that_needs_thinking_still_gets_the_critic(self):
        """What the user typed counts too, not only how the model put it."""
        self.run_mob(PLAN, GOOD, verdicts(True, True), request="is that enough?", note="- Most recent: Asked: a")
        self.assertEqual(self.mob.calls, 3)

    def test_which_questions_need_thinking(self):
        for text in ("how is my disk?", "how is my Mac doing?", "what about storage?", "check that again", "is my disk ok?",
                     "how much ram is free right now?", "how long has it been on?", "is that normal?", "and everything else?"):
            with self.subTest(text=text):
                self.assertTrue(readings.only_facts(text))
        for text in ("why is my disk full?", "will a 50 GB game fit?", "is that a lot?", "do I need more of it?",
                     "is that too long?", "should I be worried?", "am I running out of space?", "is there still room?",
                     "explain my memory", "is it better than yesterday?", "what does that mean?", "why is it slow"):
            with self.subTest(text=text):
                self.assertFalse(readings.only_facts(text))

    def test_plain_answers_say_what_needs_attention(self):
        labels = {"disk": "Disk", "memory": "Memory", "uptime": "Time on"}
        self.assertEqual(readings.plain(FACTS, labels), ["Everything looks fine.", "", "- Disk: 874 GB free of 995 GB (88% free)",
                                                         "- Memory: 94% free of 64 GB", "- Time on: on for 2 days and 3 hours"])
        full = {**FACTS, "disk": {"reading": "6% free", "status": "problem"}, "uptime": {"reading": "on for 40 days", "status": "watch"}}
        self.assertEqual(readings.plain(full, labels)[0], "Needs attention: Disk. Worth watching: Time on.")
        broken = {"memory": {"reading": "could not be read", "status": "unknown"}}
        self.assertEqual(readings.plain(broken, labels), ["Memory: Could not be read."])

    def test_workers_get_only_what_they_need(self):
        self.run_mob(PLAN, GOOD, verdicts(True, True), request="why is my disk, SECRET-WORD?")
        navigator, scout, critic = self.prompts
        self.assertNotIn("874 GB", navigator)
        self.assertNotIn("94% free", scout)
        self.assertNotIn("SECRET-WORD", critic)

    def test_only_the_navigator_sees_the_chat_note(self):
        self.run_mob(PLAN, GOOD, verdicts(True, True), request="why is that?", note="1. Asked: SECRET-WORD")
        navigator, scout, critic = self.prompts
        self.assertIn("SECRET-WORD", navigator)
        self.assertNotIn("SECRET-WORD", scout + critic)
        self.assertIn("How is my disk?", scout)
        self.assertNotIn("why is that?", scout)
        self.assertEqual(self.mob.memory, "Asked: How is my disk? Looked at: disk. Answer: Looks fine.")

    def test_invented_number_is_caught_by_code_and_retried_with_the_reason(self):
        message = self.run_mob(PLAN, BAD, GOOD, verdicts(True, True))
        self.assertIn("874 GB", message)
        self.assertIn("not in its reading: 900", self.prompts[2])

    def test_line_about_the_wrong_thing_is_caught_by_code(self):
        mixed = {**GOOD, "lines": [{"check": "disk", "text": "You have 874 GB of memory free."}]}
        self.run_mob(PLAN, mixed, GOOD, verdicts(True, True))
        self.assertIn("the disk line talks about memory", self.prompts[2])

    def test_critic_can_refuse(self):
        better = {**GOOD, "headline": "Your disk looks good."}
        self.run_mob(PLAN, GOOD, verdicts(False, True), better, verdicts(True, True))
        self.assertIn("wrong mood", self.prompts[3])
        self.assertEqual(self.result(), "checked")

    def test_two_bad_drafts_give_plain_numbers(self):
        message = self.run_mob(PLAN, BAD, BAD)
        self.assertIn("here are the numbers", message)
        self.assertIn("874 GB free of 995 GB", message)
        self.assertNotIn("900", message)
        self.assertEqual(self.result(), "numbers only")

    def test_critic_must_check_every_line(self):
        self.run_mob(PLAN, GOOD, verdicts(True), BAD)
        self.assertEqual(self.result(), "numbers only")

    def test_what_it_cannot_do_is_said_in_one_call(self):
        message = self.run_mob(itself("I can't order pizza yet.", "cannot"))
        self.assertTrue(message.startswith("I can't order pizza yet."))
        self.assertFalse((self.home / "reports").exists())

    def test_a_normal_question_takes_one_call_and_is_marked(self):
        message = self.run_mob(itself("Paris.\x1b[2J"), request="capital of France?",
                               note="Asked: about Europe")
        self.assertTrue(message.startswith("Paris."))
        self.assertTrue(message.endswith(f"\n\n{chat.NOT_CHECKED}"))
        self.assertNotIn("\x1b", message)
        self.assertIn("about Europe", self.prompts[0])                  # follow-ups work
        self.assertEqual((self.result(), self.mob.calls), ("answered", 1))
        self.assertFalse((self.home / "reports").exists())
        self.assertNotIn(chat.NOT_CHECKED, self.mob.memory)

    def test_a_long_answer_is_remembered_in_short(self):
        self.run_mob(itself("word " * 250))
        self.assertLess(len(self.mob.memory), 400)

    def test_a_helper_with_nothing_to_look_at_becomes_a_normal_question(self):
        message = self.run_mob({**PLAN, "checks": []}, {"next": "answer", "answer": "Hello."})
        self.assertEqual((message, self.mob.calls), (f"Hello.\n\n{chat.NOT_CHECKED}", 2))

    def test_an_answer_never_replaces_a_skill(self):
        message = self.run_mob({**PLAN, "answer": "It has 5 GB free."}, GOOD, verdicts(True, True))
        self.assertNotIn(chat.NOT_CHECKED, message)
        self.assertNotIn("5 GB", message)

    def test_a_vague_follow_up_looks_again_at_the_last_reading(self):
        note = "- Earlier: Asked: a Looked at: memory. Answer: b\n- Most recent: Asked: c Looked at: disk. Answer: d"
        everything = ["disk", "memory", "uptime"]
        skills = {"mac-checkup": checkup}
        for change, before, expected in (
                ({"next": "answer", "checks": []}, note, ("mac-checkup", ["disk"])),
                ({"checks": everything}, note, ("mac-checkup", ["disk"])),
                ({"checks": ["memory"]}, note, ("mac-checkup", ["memory"])),                    # a specific choice stands
                ({"checks": everything, "same": False}, note, ("mac-checkup", everything)),
                ({"next": "cannot", "checks": []}, note, ("cannot", [])),
                ({"next": "answer", "checks": []}, "- Most recent: Asked: hi Answer: Hello.", ("answer", [])),
                ({"next": "answer", "checks": []}, "", ("answer", []))):
            with self.subTest(change=change, before=before):
                self.assertEqual(routing.settle(skills, {**PLAN, "same": True, **change}, before), expected)

    def test_an_old_reading_is_never_repeated(self):
        note = "- Most recent: Asked: c Looked at: disk. Answer: You have 881 GB free of 995 GB."
        stale = {**itself("Yes, you have 881 GB free."), "same": False}
        self.assertEqual(routing.settle({"mac-checkup": checkup}, stale, note, "will it fit?"), ("mac-checkup", ["disk"]))
        for answer, said in (("Yes, 881 is odd.", "is 881 odd?"), ("It has 2 parts.", "what is an SSD?")):
            self.assertEqual(routing.settle({"mac-checkup": checkup}, itself(answer), note, said), ("answer", []))

    def test_why_gets_a_look_and_an_honest_line(self):
        good = {"headline": "All is well.", "missing": "", "lines": [
            {"check": "disk", "text": "874 GB is free."}, {"check": "memory", "text": "94% is free."},
            {"check": "uptime", "text": "It has been on for 2 days."}]}
        message = self.run_mob(itself("I can't say.", "cannot"), good, verdicts(True, True, True, True), request="why is my Mac slow?")
        self.assertTrue(message.startswith("All is well."))
        self.assertTrue(message.endswith(routing.NO_CAUSE))
        message = self.run_mob(itself("I can't restart it.", "cannot"), request="restart my Mac")
        self.assertEqual(message, "I can't restart it.")

    def test_part_it_cannot_do_is_said(self):
        message = self.run_mob({**PLAN, "cannot": "I can't delete files yet."}, GOOD, verdicts(True, True))
        self.assertTrue(message.endswith("I can't delete files yet."))

    def test_out_of_scope_answers_are_blocked_without_a_retry(self):
        for answer in ("sorry", "[]", {**PLAN, "command": "rm"}, {**PLAN, "checks": ["passwords"]},
                       {**PLAN, "next": "delete"}, {**PLAN, "cannot": "x" * 201}):
            with self.subTest(answer=answer):
                message = self.run_mob(answer)
                self.assertIn("outside its job", message)
                self.assertEqual((self.result(), self.mob.calls), ("blocked", 1))
        self.assertFalse((self.home / "reports").exists())

    def test_budget_and_repeats(self):
        self.run_mob(itself("No.", "cannot"))
        with self.assertRaisesRegex(loop.Stop, "same thing twice"):
            self.mob.ask("navigator", routing.navigator_task(self.mob.skills), chat.given("", "why is my disk like this?"), routing.navigator_form(self.mob.skills))
        self.mob.calls = loop.BUDGET
        with self.assertRaisesRegex(loop.Stop, "more steps"):
            self.mob.ask("navigator", routing.navigator_task(self.mob.skills), "new", routing.navigator_form(self.mob.skills))

    def test_driver_never_overwrites(self):
        (self.home / "reports").mkdir()
        (self.home / "reports" / "0001.md").write_text("mine")
        with self.assertRaises(FileExistsError):
            self.run_mob(PLAN, GOOD, verdicts(True, True))
        self.assertEqual((self.home / "reports" / "0001.md").read_text(), "mine")

    def test_one_request_at_a_time(self):
        with thread.one_at_a_time(self.home / "threads"):
            with self.assertRaises(thread.Busy):
                with thread.one_at_a_time(self.home / "threads"):
                    pass


class CheckupTest(unittest.TestCase):
    def test_real_readings(self):
        facts = checkup.look()
        self.assertEqual(tuple(facts), checkup.CHECKS)
        for fact in facts.values():
            self.assertIn(fact["status"], {"ok", "watch", "problem"})

    def test_failed_reading_is_unknown(self):
        with mock.patch.object(checkup, "run", side_effect=OSError):
            self.assertEqual(checkup.look()["memory"], {"reading": "could not be read", "status": "unknown"})


if __name__ == "__main__":
    unittest.main()
