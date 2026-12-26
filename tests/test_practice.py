"""Checks the practice scoring. Does not need a model."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "practice"))
import read_test  # noqa: E402


class PracticeTest(unittest.TestCase):
    def test_every_answer_has_a_picture(self):
        answers = json.loads((ROOT / "practice" / "answers.json").read_text())
        pictures = {p.stem for p in (ROOT / "practice" / "receipts").glob("*.png")}
        self.assertEqual(set(answers), pictures)
        for expected in answers.values():
            self.assertLessEqual(set(expected), {"kind", *read_test.FACTS})

    def test_judge(self):
        cases = [("total", "84.270", "84.27", "right"), ("total", "50.66", "-50.66", "wrong"),
                 ("total", "$84.27", "84.27", "wrong"), ("total", "86.65", "unknown", "wrong"),
                 ("total", "unknown", "84.27", "missed"), ("total", "Unknown", "unknown", "right"),
                 ("date", "2025-03-18", "unknown", "wrong"), ("date", "unknown", "2025-03-14", "missed"),
                 ("property", "none", "unknown", "right"), ("total", "none", "84.27", "missed"),
                 ("property", "property a", "Property A", "right"), ("kind", "receipt", "other", "wrong")]
        for name, value, expected, outcome in cases:
            with self.subTest(value=value, expected=expected):
                self.assertEqual(read_test.judge(name, value, expected), outcome)

    def test_read_form(self):
        facts = {name: {"proof": "none", "value": None} for name in read_test.FACTS}
        reply = "```json\n" + json.dumps({"kind": "other", **facts}) + "\n```"
        self.assertEqual(read_test.read_form(reply)["total"]["value"], "unknown")
        for bad in ("", "sorry", "{}", '{"kind": "receipt"'):
            with self.subTest(bad=bad), self.assertRaises((ValueError, KeyError)):
                read_test.read_form(bad)


if __name__ == "__main__":
    unittest.main()
