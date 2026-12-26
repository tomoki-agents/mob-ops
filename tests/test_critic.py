"""Critic check tests. They use temporary folders only, never a real NAS."""
import contextlib
import io
import json
import os
import unittest
from unittest import mock

import test_driver
from test_driver import DATA, ROOT

import critic


class CriticTest(test_driver.Base):
    def setUp(self):
        super().setUp()
        self.acquire()
        self.stage()
        self.bead()
        self.file = self.run_dir / "beads" / "receipt-1.bead.md"
        self.good = self.file.read_text()

    def failed(self, attempt=1, bead="receipt-1"):
        results = critic.check(self.nas, self.run_dir, bead, attempt)
        return {name for name, problems in results.items() if problems}

    def test_good_document_passes_and_nothing_is_written(self):
        before = sorted(self.tmp.rglob("*"))
        self.assertEqual(self.failed(), set())
        self.assertEqual(sorted(self.tmp.rglob("*")), before)

    def test_example_bead_has_valid_facts(self):
        text = (ROOT / "beads" / "examples" / "receipt-001.bead.md").read_text()
        (self.run_dir / "beads" / "receipt-001.bead.md").write_text(text)
        header, facts, problems = critic.read_bead(self.run_dir, "receipt-001")
        self.assertEqual(header["source"], "inbox/scan-001.pdf")
        self.assertEqual((problems, critic.check_facts(facts)), ([], []))
        self.assertEqual(critic.check_layout(facts, header["planned_dst"]), [])

    def test_bad_beads(self):
        cases = [
            ("| 2026 |", "| null |", "facts"),
            ("| 2026 |", "| 26 |", "facts"),
            ("| property-a |", "| Unknown |", "facts"),
            ("| USD |", "| $ |", "facts"),
            ('| "-84.27" |', '| "84.27 or 90.00" |', "facts"),
            ('| "-84.27" |', "|  |", "facts"),
            ('p1: "USD"', "", "facts"),
            ('p1: "USD"', "assumed", "facts"),
            ("| currency |", "| curency |", "facts"),
            ("## Facts", "## Guesses", "facts"),
            ("| currency | yes", "| total | yes", "bead"),
            ('p1: "USD"', 'p1: "a | b"', "bead"),
            ("run_id: run-1", "run_id: run-2", "bead"),
            ("sha256:", "sha256: x\nsha256:", "bead"),
            ("source: inbox/scan.pdf", "source: inbox/other.pdf", "paths"),
            ("archive/2026/property-a/a.pdf", "archive/../inbox/a.pdf", "paths"),
            ("archive/2026/property-a/a.pdf", "inbox/a.pdf", "paths"),
            (f"sha256: {test_driver.SHA}", "sha256: " + "0" * 64, "hashes"),
        ]
        for old, new, expected in cases:
            with self.subTest(new=new):
                self.assertIn(old, self.good)
                self.file.write_text(self.good.replace(old, new))
                self.assertIn(expected, self.failed())

    def test_missing_or_unsafe_bead(self):
        self.assertIn("bead", self.failed(bead="../beads/receipt-1"))
        self.file.unlink()
        self.assertIn("bead", self.failed())

    def test_changed_files(self):
        self.staged.write_bytes(b"changed")
        self.assertEqual(self.failed(), {"hashes"})
        self.staged.write_bytes(DATA)
        self.source.write_bytes(b"changed")
        self.assertEqual(self.failed(), {"hashes"})

    def test_archive_path_already_taken(self):
        target = self.nas / "archive" / "2026" / "property-a" / "a.pdf"
        target.parent.mkdir(parents=True)
        target.write_bytes(DATA)
        self.assertEqual(self.failed(), set())
        target.write_bytes(b"other")
        self.assertEqual(self.failed(), {"archive_path"})

    def test_archive_path_must_fit_the_facts(self):
        for path in ("2025/property-a/a.pdf", "2026/property-b/a.pdf",
                     "2026/property-ab/a.pdf", "2026/a.pdf", "a.pdf"):
            with self.subTest(path=path):
                self.file.write_text(self.good.replace("2026/property-a/a.pdf", path))
                self.assertEqual(self.failed(), {"archive_path"})

    def test_archive_symlink_outside_is_refused(self):
        (self.nas / "archive").symlink_to(self.tmp)
        self.assertEqual(self.failed(), {"paths"})

    def test_wrong_attempt_and_damaged_ledger(self):
        self.assertEqual(self.failed(attempt=2), {"hashes"})
        ledger = self.run_dir / "ledger.jsonl"
        ledger.write_bytes(ledger.read_bytes()[:-5])
        self.assertIn("records", self.failed())

    def test_exit_codes(self):
        def run(root):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"MOB_NAS_ROOT": str(root)}), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = critic.main([str(self.run_dir), "--bead", "receipt-1", "--attempt", "1"])
            return code, out.getvalue()
        self.assertEqual(run(self.nas)[0], 0)
        self.assertEqual(run(self.tmp / "unmounted")[0], 2)
        self.file.write_text(self.good.replace("| USD |", "| null |"))
        code, out = run(self.nas)
        self.assertEqual((code, json.loads(out)["failed_checks"]), (1, ["facts"]))


if __name__ == "__main__":
    unittest.main()
