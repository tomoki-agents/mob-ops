import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mob.domain import room
from mob.harness import thread
from mob.harness.request import mob as plug_in
from skills.mac_checkup import skill as checkup
from skills.nas import skill as nas

NAS = {"nas": {"reading": "8.2 TB free of 16.0 TB (51% free)", "status": "ok", "free": 8.2e12, "total": 16e12}}
MAC = {"disk": {"reading": "881 GB free of 995 GB (89% free)", "status": "ok", "free": 881e9, "total": 995e9},
       "memory": {"reading": "94% free of 64 GB", "status": "ok"}, "uptime": {"reading": "on for 5 hours", "status": "ok"}}


def ask(said, facts=NAS, skill=nas, request=None, chat=None):
    return room.answer(said, request or said, chat or said, facts, skill)


class RoomTest(unittest.TestCase):
    def test_yes_no_and_only_just(self):
        self.assertEqual(ask("will 2 TB of video fit on my NAS?"), "NAS: Yes, 2 TB fits. That would leave about 6.2 TB free of 16 TB (39% free).")
        self.assertEqual(ask("is there room for 8,000 GB?"), "NAS: Yes, but only just. That would leave about 200 GB free of 16 TB (1% free).")
        self.assertEqual(ask("can it hold 9.5TB?"), "NAS: No, 9.5 TB doesn't fit. Only 8.2 TB is free of 16 TB, so you'd need about 1.3 TB more.")
        self.assertIn("Yes, 50 GB fits. That would leave about 831 GB free of 995 GB", ask("will a 50 gig game fit on my Mac?", MAC, checkup))
        self.assertIn("Yes, but only just.", ask("will 8.2 TB fit?"))      # Exactly full.

    def test_other_questions_go_to_the_scout_and_critic(self):
        for said in ("will it fit?", "will 2 TB fit if I delete the old videos?", "will 2 TB of video and 500 GB of photos fit?",
                     "will 10 games of 50 GB fit?", "will two copies of 2 TB fit?", "how many 50 GB games fit?", "will 2 TB a month fit?",
                     "will my photos fit in 500 GB?", "will 40 GB fit on a 64 GB card?", "will a 4 TB drive fit in my NAS?",
                     "will a 4 TB hard drive fit?", "won't 2 TB fit?", "why is 2 TB free?", "is 2 TB a lot?", "is 2 TB/s enough room?",
                     "will 0 GB fit?", "will 2 TB fit after RAID?"):
            with self.subTest(said):
                self.assertIsNone(ask(said))

    def test_memory_is_not_disk_space(self):
        self.assertIsNone(ask("will a 40 GB model fit in my memory?", MAC, checkup))
        self.assertIsNone(ask("will a 40 GB model fit in my memory?", {"disk": MAC["disk"]}, checkup))
        self.assertIsNone(ask("will 40 GB fit?", {"memory": MAC["memory"]}, checkup))

    def test_the_model_cannot_bring_its_own_size(self):
        meaning = "Will 300 GB of photos fit on my NAS?"
        self.assertIn("Yes, 300 GB fits", ask("will they fit on the NAS?", request=meaning, chat="- Asked: I have 300 GB of photos\nwill they fit?"))
        for chat in ("will they fit?", "- Asked: I have 300 TB of photos", "- Asked: I have 300 photos"):
            with self.subTest(chat):
                self.assertIsNone(ask("will they fit on the NAS?", request=meaning, chat=chat))
        # The model left out the hard part.
        self.assertIsNone(ask("will they fit if I delete the videos?", request=meaning, chat="300 GB"))
        self.assertIsNone(ask("will 2 TB a year fit?", request="Will 2 TB fit?", chat="2 TB"))

    def test_from_question_to_answer_in_one_call(self):
        plan = {"meaning": "Will 2 TB of video fit on my NAS?", "same": False, "next": "nas", "checks": [], "more": [], "cannot": "", "answer": ""}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(nas, "look", return_value=NAS):
            home = Path(tmp)
            (home / "threads").mkdir()
            mob = plug_in(thread.Thread(home / "threads", home / "reports"), lambda prompt, form: (json.dumps(plan), 1, 1), skills={"nas": nas})
            self.assertIn("NAS: Yes, 2 TB fits.", mob.run("will 2 TB of video fit on my NAS?"))
            self.assertEqual(mob.calls, 1)
            self.assertNotIn("6.2", mob.memory)     # Numbers get old, so they stay out of the chat note.

    def test_both_disks_bring_their_sizes(self):
        self.assertLessEqual({"free", "total"}, set(checkup.disk()))


if __name__ == "__main__":
    unittest.main()
