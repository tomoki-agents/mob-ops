"""Mob loop tests with a scripted stand-in for the model. No model server is used."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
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
PLAN = {"meaning": "How is my disk?", "same": False, "next": "mac-checkup", "checks": ["disk"], "more": [], "cannot": "", "answer": ""}


def itself(answer, kind="answer"):
    return {"meaning": "", "same": False, "next": kind, "checks": [], "more": [], "cannot": "", "answer": answer}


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

    def run_mob(self, *answers, request="why is my disk like this?", note="", skills=None, show=lambda who, text: None):
        script = list(answers)

        def ask(prompt, form):
            self.prompts.append(prompt)
            answer = script.pop(0)
            return answer if isinstance(answer, str) else json.dumps(answer), 100, 10
        self.mob = plug_in(thread.Thread(self.home / "threads", self.home / "reports"), ask, show, skills)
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
        message = self.run_mob(itself("I can't order pizza yet.", "cannot"), request="order a pizza")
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
                ({"checks": ["memory"], "meaning": "And memory?"}, note, ("mac-checkup", ["memory"])),                    # a specific choice stands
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
        message = self.run_mob(itself("I can't order it.", "cannot"), request="order a new Mac")
        self.assertEqual(message, "I can't order it.")

    def test_two_parts_give_one_answer(self):
        disk = {"meaning": "How is my disk?", "next": "mac-checkup", "checks": ["disk"]}
        plan = {**PLAN, "meaning": "Find it.", "next": "finder", "checks": [], "more": [disk],
                "cannot": "I need another helper for that."}
        finder = SimpleNamespace(TITLE="Finder", CHECKS=("find",), LOOK_FIRST=False, MENU="", HINT="", TOPICS="", OFFER="",
                                 ASKS={"find": "search your files"}, WHY="I can't see them",
                                 search=lambda text: ([text], [{"file": "a.md", "score": 9, "line": 0, "text": ""}], False), open_file=None)
        said = []
        message = self.run_mob(plan, request="find it and check my disk", skills={"finder": finder, "mac-checkup": checkup},
                               show=lambda who, text: said.append((who, text)))
        self.assertEqual(message, "Finder\nI found one file:\n\n- a.md\n\n"
                                  "Mac check-up\nDisk: 874 GB free of 995 GB (88% free). Looks fine.")
        self.assertEqual((self.mob.calls, self.result()), (1, "checked"))
        self.assertIn(("NAVIGATOR", "Asking the Scout to search your files, because I can't see them; and to check the disk, "
                                    "because that changes all the time"), said)
        self.assertNotIn("874", self.mob.memory)

        for line, kept in (("I cannot search inside files myself.", False), ("I can't delete files.", True)):
            message = self.run_mob({**plan, "cannot": line}, skills={"finder": finder, "mac-checkup": checkup})
            self.assertEqual(line in message, kept)

        finder.search = mock.Mock(side_effect=OSError("it is private"))      # One part fails, and the other still counts.
        message = self.run_mob(plan, skills={"finder": finder, "mac-checkup": checkup})
        self.assertIn("I couldn't do this part. I couldn't look there: it is private.", message)
        self.assertIn("874 GB free", message)
        self.assertEqual(self.result(), "stopped")

    def test_its_own_answer_and_a_look_together(self):
        disk = {"meaning": "How is my disk?", "next": "mac-checkup", "checks": ["disk"]}
        message = self.run_mob({**itself("RAID joins disks."), "more": [disk]}, request="what is RAID, and how is my disk?")
        self.assertTrue(message.startswith(f"RAID joins disks.\n\n{chat.NOT_CHECKED}\n\nMac check-up\nDisk: 874 GB"))
        self.assertEqual(self.result(), "answered")     # Part of it was not checked, so it does not count as checked.

    def test_no_empty_answer_when_the_helpers_have_it_all(self):
        disk = {"meaning": "How is my disk?", "next": "mac-checkup", "checks": ["disk"]}
        message = self.run_mob({**itself(""), "more": [disk]}, request="how is my disk?")
        self.assertEqual(message, "Disk: 874 GB free of 995 GB (88% free). Looks fine.")

    def test_a_part_that_no_page_covers_is_answered_anyway(self):
        page = SimpleNamespace(TITLE="Explain", CHECKS=("design", "rules"), LOOK_FIRST=False, MENU="", HINT="", TOPICS="", OFFER="",
                               ASKS={"design": "read the design page"}, WHY="it is written there", read=lambda name: "# Design\nPanes.")
        plan = {**PLAN, "checks": ["disk", "memory", "uptime"],
                "more": [{"meaning": "What is RAID?", "next": "explain", "checks": ["design"]}]}
        message = self.run_mob(plan, {"covered": False, "bluf": "", "points": [], "steps": []},
                               {"next": "answer", "answer": "RAID joins disks."},
                               request="what is RAID, and how is my memory?", skills={"explain": page, "mac-checkup": checkup})
        self.assertIn("Memory: 94% free of 64 GB", message)
        self.assertNotIn("Time on", message)        # The user named one check, so the others are left alone.
        self.assertTrue(message.endswith(f"RAID joins disks.\n\n{chat.NOT_CHECKED}"))
        self.assertEqual(self.result(), "answered")

    def test_a_part_for_the_navigator_itself(self):
        mine = {"meaning": "What is RAID?", "next": "answer", "checks": []}
        message = self.run_mob({**PLAN, "more": [mine]}, {"next": "answer", "answer": "RAID joins disks."},
                               request="how is my disk, and what is RAID?")
        self.assertTrue(message.startswith("Mac check-up\nDisk: 874 GB free"))
        self.assertTrue(message.endswith(f"RAID joins disks.\n\n{chat.NOT_CHECKED}"))
        self.assertEqual((self.mob.calls, self.result()), (2, "answered"))
        self.assertEqual(routing.others({"mac-checkup": checkup}, {**itself("Hi."), "more": [mine]}), [])

    def test_a_request_to_explain_brings_the_layout_along(self):
        self.assertIn(chat.LAYOUT, chat.given("", "Explain DNS"))
        self.assertNotIn(chat.LAYOUT, chat.given("", "what is DNS?"))

    def test_a_big_job_stops_before_any_work(self):
        made = {"goal": "A plan.", "slices": [{"tool": "none", "ask": "", "does": "Write the plan", "owner": "Driver", "done": "You can read it"}]}
        message = self.run_mob(made, request="write me a full backup plan")
        self.assertTrue(message.startswith("This is a big job: it writes something long, and it touches backups."))
        self.assertEqual((self.mob.calls, self.result()), (1, "needs a plan"))
        self.assertEqual([item["owner"] for item in self.mob.job["slices"]], ["Driver", "Critic"])  # Code adds the review.
        self.assertTrue(self.mob.job["firm"])
        self.assertFalse((self.home / "reports").exists())
        self.assertIn("0 of 2 slices done", self.mob.memory)
        self.assertTrue(self.run_mob(itself("Cats sleep a lot."), request="write an essay about cats, just answer").startswith("Cats"))
        self.assertIn("a plan first, as you asked", self.run_mob(made, request="/plan what is RAID?"))

    def test_a_job_can_turn_out_to_be_big(self):
        spelled_out = {**itself("Sure."), "meaning": "Write a guide to backups."}
        made = {"goal": "A guide.", "slices": [{"tool": "none", "ask": "", "does": "Write it", "owner": "Driver", "done": "You can read it"}]}
        message = self.run_mob(spelled_out, made, request="yes, do that", note="- Most recent: Asked: about guides Answer: Shall I?")
        self.assertIn("it touches backups", message)
        item = {"meaning": "What is RAID?", "next": "answer", "checks": []}
        parts = [{**item, "meaning": f"Question {number}?"} for number in range(3)]
        self.assertIn("it has 4 separate parts", self.run_mob({**PLAN, "more": parts}, made, request="four things"))

    def test_two_questions_for_one_helper_both_count(self):
        item = {"meaning": "What is RAID?", "next": "answer", "checks": []}
        plan = {**PLAN, "more": [item, {**item, "meaning": "What is DNS?"}, item]}
        self.assertEqual([part[2] for part in routing.others({"mac-checkup": checkup}, plan)], ["What is RAID?", "What is DNS?"])

    def test_checks_named_in_the_question_are_not_forgotten(self):
        skills = {"mac-checkup": checkup}
        plan = {**PLAN, "meaning": "Check the disk, memory, and uptime.", "checks": ["uptime"]}
        self.assertEqual(routing.settle(skills, plan, ""), ("mac-checkup", ["disk", "memory", "uptime"]))
        self.assertEqual(routing.settle(skills, PLAN, ""), ("mac-checkup", ["disk"]))
        note = "- Most recent: Asked: c Looked at: uptime. Answer: d"
        wide = {**plan, "same": True}
        self.assertEqual(routing.settle(skills, wide, note, "check everything again")[1], ["disk", "memory", "uptime"])
        self.assertEqual(routing.settle(skills, wide, note, "so am I good?")[1], ["uptime"])
        gave_up = itself("", "cannot")
        self.assertEqual(routing.settle(skills, gave_up, "", "why is my disk filling up?"), ("mac-checkup", ["disk"]))
        self.assertEqual(routing.settle(skills, gave_up, "", "why is the sky blue?"), ("cannot", []))

    def test_code_tidies_the_list_of_parts(self):
        skills = {"mac-checkup": checkup}
        item = {"meaning": "And memory?", "next": "mac-checkup", "checks": ["memory"]}
        plan = {**PLAN, "more": [item, item, {**item, "checks": []}, {**item, "meaning": " "}]}
        more = routing.others(skills, plan)
        self.assertEqual(more, [("mac-checkup", ["memory"], "And memory?")])
        self.assertEqual(routing.joined(skills, [("mac-checkup", ["disk"], "Disk?"), *more]),
                         [("mac-checkup", ["disk", "memory"], "Disk? And memory?")])
        self.assertIn("outside its job", self.run_mob({**PLAN, "more": [item] * (routing.MOST_PARTS + 1)}))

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
        self.run_mob(itself("No.", "cannot"), request="order a pizza")
        with self.assertRaisesRegex(loop.Stop, "same thing twice"):
            self.mob.ask("navigator", routing.navigator_task(self.mob.skills), chat.given("", "order a pizza"), routing.navigator_form(self.mob.skills))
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
