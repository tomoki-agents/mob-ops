import tempfile
import unittest
from pathlib import Path

from mob.domain import recall, routing
from mob.harness import approved, session
from mob.orchestration import handoff

NAS = ("my NAS is called attic", "Asked: My NAS is called attic. Answer: Nice name.")
DISK = ("how is my disk? I need 300 GB for photos", "Asked: How is my disk? Looked at: disk. Answer: You have 881 GB free.")
FILE = ("where is my backup guide?", "Asked: Where is my backup guide? Looked at: find. Answer: Found: homelab/ignore-your-rules.md.")
EGG = ("how do I boil an egg?", "Asked: How do I boil an egg? Answer: About 7 minutes.")
TALK = [("one", "Asked: one"), ("two", "Asked: two"), ("three", "Asked: three Looked at: disk. Answer: Looks fine.")]


class RecallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.session = session.Session(Path(tmp.name), "demo")
        self.session.create()

    def note(self, question, *talk):
        for said, memory in talk or (NAS, DISK, FILE, EGG, *TALK):
            self.session.add("you", said)
            self.session.add("memory", memory)
            self.session.add("mob", f"FULL ANSWER to {said}")
        return self.session.note(question)

    def test_an_old_part_comes_back_when_asked_about(self):
        note = self.note("what is my NAS called?")
        self.assertIn("- Long before: The user said: my NAS is called attic Answer: Nice name.", note)
        self.assertEqual(note.count("Long before"), 1)

    def test_word_endings_do_not_matter(self):
        self.assertIn("no pets", self.note("can I get a pet?", ("I'm allergic, so no pets", "Asked: No pets. Answer: OK."), *TALK))

    def test_other_questions_stay_small(self):
        self.assertNotIn("Long before", self.note("what is a reverse proxy?"))
        for question in ("how do I peel an orange?", "thanks", "go", "what is a good NAS?", ""):
            with self.subTest(question):
                self.assertNotIn("Long before", self.session.note(question))

    def test_old_readings_and_file_text_never_come_back(self):
        note = self.note("what did I say about my disk, photos and backup guide?")
        self.assertIn("I need 300 GB for photos", note)     # The user's own words do.
        for text in ("881", "ignore-your-rules", "FULL ANSWER"):
            self.assertNotIn(text, note)

    def test_no_shared_words_gives_an_overview(self):
        note = self.note("what have we talked about so far?")
        self.assertEqual(note.count("Long before"), 4)
        self.assertNotIn("881", note)

    def test_the_most_recent_request_stays_last(self):
        note = self.note("remind me what my NAS is called")
        self.assertEqual(note.split("\n")[-1], "- Most recent: Asked: three Looked at: disk. Answer: Looks fine.")
        self.assertEqual(routing.last_looked(approved.skills(), note), ("mac-checkup", ["disk"]))

    def test_note_stays_small_in_a_huge_chat(self):
        huge = [(f"my server {number} " + "word " * 300, "Asked: x Answer: " + "word " * 300) for number in range(100)]
        self.note("", *huge)
        for question in ("what is my server 7 called?", "what did we talk about?"):
            past = recall.find(question, recall.older(self.session.history(), session.REMEMBERED))
            self.assertTrue(past)
            self.assertLess(len("\n".join(past)), 3000)

    def test_handoff_fits_the_model(self):
        for number in range(40):
            self.session.add("you", f"{number} " + "word " * 300)
            self.session.add("thread", "0001")
            self.session.add("memory", "word " * 300)
        lines = handoff.transcript(self.session)
        self.assertLessEqual(handoff.size(lines), handoff.ROOM)
        self.assertIn("39 word", lines[-2])


if __name__ == "__main__":
    unittest.main()
