import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from mob.domain import readings
from mob.harness import thread, watch
from mob.harness.request import mob as plug_in
from skills.nas import skill


class NasTest(unittest.TestCase):
    """Always a made-up drive in a temporary folder, never the real NAS."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "Attic").mkdir()
        for thing, value in (("VOLUMES", self.home), ("NAME_FILE", self.home / "nas.txt"), ("asking", None)):
            patch = mock.patch.object(skill, thing, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.call_it("Attic\n")

    def call_it(self, name):
        (self.home / "nas.txt").write_text(name)

    def look(self, free=8.2e12, total=16e12, connected=True):
        with mock.patch.object(os.path, "ismount", return_value=connected), \
                mock.patch.object(shutil, "disk_usage", return_value=mock.Mock(free=free, total=total)) as asked:
            fact = skill.look()["nas"]
        self.asked = [call.args[0] for call in asked.call_args_list]
        return fact["reading"], fact["status"]

    def test_space_and_status(self):
        self.assertEqual(self.look(), ("8.2 TB free of 16.0 TB (51% free)", "ok"))
        self.assertEqual(self.asked, [self.home / "Attic"])
        self.assertEqual(self.look(free=2.4e12)[1], "watch")
        self.assertEqual(self.look(free=9e11), ("900 GB free of 16.0 TB (6% free)", "problem"))
        self.assertEqual(self.look(total=0), ("could not be read", "unknown"))

    def test_not_connected_never_shows_the_macs_own_disk(self):
        self.assertEqual(self.look(connected=False), ("not connected to this Mac", "unknown"))
        self.assertEqual(self.asked, [])
        self.assertEqual(skill.look()["nas"]["reading"], "not connected to this Mac")   # A real folder that is not a drive.
        self.assertEqual(readings.plain(skill.look(), skill.LABELS), ["NAS: Not connected to this Mac."])

    def test_only_a_plain_name_is_accepted(self):
        for name in ("", "/", "..", ".", "../etc", "Attic/private", "/Users", ".hidden", "a\nb", "x" * 100):
            with self.subTest(name):
                self.call_it(name)
                self.assertIn("not set up yet", self.look()[0])
                self.assertEqual(self.asked, [])
        (self.home / "nas.txt").unlink()
        self.assertIn("not set up yet", self.look()[0])

    def test_a_nas_that_hangs_does_not_hang_the_mob(self):
        wake = threading.Event()
        self.addCleanup(wake.set)
        with mock.patch.object(skill, "WAIT", 0.05), mock.patch.object(skill, "space", side_effect=lambda folder: wake.wait(5)) as space:
            started = time.monotonic()
            for _ in range(3):
                self.assertEqual(skill.look()["nas"]["reading"], "did not answer in time")
            self.assertLess(time.monotonic() - started, 1)
            self.assertEqual(space.call_count, 1)       # They don't pile up.

    def test_the_pane_lets_the_nas_sleep(self):
        looks = mock.Mock(EVERY=300, LABELS={"nas": "NAS"}, look=mock.Mock(return_value={"nas": {"reading": "x", "status": "ok"}}))
        kept = {}
        with mock.patch.object(time, "monotonic", side_effect=lambda: self.now):
            for self.now in (0, 30, 299, 300, 330):
                self.assertEqual(watch.readings({"nas": looks}, kept), [("NAS", "x", "ok")])
        self.assertEqual(looks.look.call_count, 2)

    def test_not_connected_needs_no_thinking(self):
        plan = {"meaning": "Will 2 TB fit on my NAS?", "same": False, "next": "nas", "checks": [], "more": [], "cannot": "", "answer": ""}
        for folder in ("threads", "reports"):
            (self.home / folder).mkdir()
        mob = plug_in(thread.Thread(self.home / "threads", self.home / "reports"), lambda prompt, form: (json.dumps(plan), 1, 1),
                      skills={"nas": skill})
        self.assertEqual(mob.run("will 2 TB fit on my NAS?"), "NAS: Not connected to this Mac.")
        self.assertEqual(mob.calls, 1)

    def test_its_name_never_goes_to_github(self):
        self.assertIn("/nas.txt", (Path(skill.__file__).parents[2] / ".gitignore").read_text().splitlines())


if __name__ == "__main__":
    unittest.main()
