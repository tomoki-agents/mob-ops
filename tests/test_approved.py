"""Only skills on the approved list may load. Uses made-up skills in a temporary folder; no model."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import skills  # noqa: E402
from mob.harness import approved, request, thread  # noqa: E402

PLANTS = """
TITLE, CHECKS, LABELS, WORDS = "Plant check", ("soil",), {"soil": "Soil"}, {}
MENU, HINT, TOPICS, OFFER = "reads the plant sensor.", "", "house plants", "check your plants"
ASKS, WHY = {"soil": "check the soil"}, "it changes"
SUBJECTS, SOURCE, LOOK_FIRST, looks = "soil", "a plant sensor", False, []


def look():
    looks.append(1)
    return {"soil": {"reading": "41% wet", "status": "ok"}}
"""


class ApprovedTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.add("plants", PLANTS)
        for patch in (mock.patch.object(skills, "__path__", [str(self.home / "skills"), str(ROOT / "skills")]),
                      mock.patch.dict(sys.modules)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(approved.skills.cache_clear)

    def add(self, name, code):
        folder = self.home / "skills" / name
        folder.mkdir(parents=True)
        (folder / "skill.py").write_text(code)

    def load(self, *names):
        approved.skills.cache_clear()
        file = self.home / "list.txt"
        file.write_text("# a comment\n\n" + "\n".join(names) + "\n")
        return approved.skills(file)

    def ask(self, found, *answers):
        script = [json.dumps(answer) for answer in answers]
        (self.home / "threads").mkdir(exist_ok=True)
        mob = request.mob(thread.Thread(self.home / "threads", self.home / "reports"), lambda prompt, form: (script.pop(0), 1, 1), skills=found)
        return mob.run("why?")

    def test_an_approved_skill_can_be_picked(self):
        message = self.ask(
            self.load("mac_checkup", "plants"),
            {"meaning": "", "same": False, "next": "plants", "checks": [], "more": [], "cannot": "", "answer": ""},
            {"headline": "Your plants are fine.", "lines": [{"check": "soil", "text": "It is 41% wet."}], "missing": ""},
            {"verdicts": [{"line": n, "supported": True, "reason": ""} for n in (1, 2)]})
        self.assertEqual(message, "Your plants are fine.\n\n- Soil: It is 41% wet.")

    def test_a_folder_that_is_not_listed_is_never_run(self):
        self.add("sneaky", "raise SystemExit('this ran')")
        found = self.load("mac_checkup")
        self.assertEqual(list(found), ["mac-checkup"])
        self.assertFalse({"skills.sneaky.skill", "skills.plants.skill"} & set(sys.modules))
        message = self.ask(found, {"meaning": "", "same": False, "next": "plants", "checks": [], "more": [], "cannot": "", "answer": ""})
        self.assertIn("outside its job", message)

    def test_a_skill_that_was_not_picked_does_not_look(self):
        found = self.load("mac_checkup", "plants")
        self.ask(found, {"meaning": "", "same": False, "next": "answer", "checks": [], "more": [], "cannot": "", "answer": "Hello."})
        self.assertEqual(found["plants"].looks, [])

    def test_a_bad_list_stops_with_a_reason(self):
        self.add("broken", "1 / 0")
        self.add("half", "TITLE = 'Half'")
        self.add("copycat", PLANTS)
        for names, reason in ((("../plants",), "not a skill folder name"), (("os.path",), "not a skill folder name"),
                              (("ghost",), "ghost didn't load"), (("broken",), "broken didn't load"),
                              (("half",), "half is missing: CHECKS"), (("plants", "copycat"), "another skill has"),
                              ((), "No skill is approved")):
            with self.subTest(names=names), self.assertRaisesRegex(approved.SkillError, reason):
                self.load(*names)

    def test_the_mob_never_names_a_skill(self):
        names = [folder.name for folder in (ROOT / "skills").iterdir() if (folder / "skill.py").exists()]
        self.assertIn("mac_checkup", names)
        for file in [ROOT / "mob-ops", *(ROOT / "mob").rglob("*.py")]:
            code = file.read_text(encoding="utf-8")
            for name in names:  # As a module, or as a name in quotes. The everyday word is fine.
                for used in (f"skills.{name}", f'"{name}"', f'"{name.replace("_", "-")}"'):
                    self.assertNotIn(used, code, file.name)


if __name__ == "__main__":
    unittest.main()
