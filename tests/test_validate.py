"""Run with: python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runners"))
import validate  # noqa: E402

FIXTURES = ROOT / "fixtures" / "runs"


class ValidateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def copy(self, name):
        target = self.tmp / name
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(FIXTURES / name, target)
        return target

    def edit(self, run, file, line, **changes):
        """Change fields on one line (0-based) of a run file."""
        lines = (run / file).read_text().splitlines()
        lines[line] = json.dumps({**json.loads(lines[line]), **changes})
        (run / file).write_text("\n".join(lines) + "\n")

    def assertViolation(self, run, expected):
        errors = validate.validate_run(run)
        self.assertTrue(any(expected in e for e in errors), f"{expected!r} not in {errors}")

    def test_fixtures_are_valid(self):
        for run in sorted(FIXTURES.iterdir()):
            with self.subTest(run.name):
                self.assertEqual(validate.validate_run(run), [])

    def test_schema_note_examples_match(self):
        note = (ROOT / "policies" / "ledger-schema.md").read_text()
        blocks = [b.split("```")[0] for b in note.split("```json\n")[1:]]
        self.assertEqual(len(blocks), 3)
        for block, fields in zip(blocks, (validate.LEDGER, validate.LEASE, validate.REJECTED)):
            self.assertEqual(
                validate.check_record(json.loads(block), fields, "run-example", "note"), [])

    def test_bad_field_values(self):
        cases = [
            ("ledger.jsonl", {"v": 2}, "invalid v"),
            ("ledger.jsonl", {"bytes": True}, "invalid bytes"),
            ("ledger.jsonl", {"attempt": 4}, "invalid attempt"),
            ("ledger.jsonl", {"ts": "2026-02-30T18:00:00Z"}, "invalid ts"),
            ("ledger.jsonl", {"ts": "2026-01-15T18:04:05-06:00"}, "invalid ts"),
            ("ledger.jsonl", {"sha256": "A" * 64}, "invalid sha256"),
            ("ledger.jsonl", {"action": "delete"}, "invalid action"),
            ("ledger.jsonl", {"action": []}, "invalid action"),
            ("ledger.jsonl", {"src": "/inbox/a.pdf"}, "invalid src"),
            ("ledger.jsonl", {"src": "inbox/../archive/a.pdf"}, "invalid src"),
            ("ledger.jsonl", {"extra": 1}, "unknown field"),
            ("ledger.jsonl", {"run_id": "other"}, "does not match the folder"),
            ("rejected.jsonl", {"role": "critic"}, "invalid role"),
            ("rejected.jsonl", {"reason": "because"}, "invalid reason"),
            ("lease.json", {"epoch": 0}, "invalid epoch"),
            ("lease.json", {"expires_at": "2026-01-15T18:00:00Z"}, "expires_at must be after"),
            ("lease.json", {"released_at": "2026-01-15T17:00:00Z"}, "released_at is before"),
        ]
        for file, changes, expected in cases:
            with self.subTest(file=file, changes=changes):
                run = self.copy("run-quarantined")
                self.edit(run, file, 0, **changes)
                self.assertViolation(run, expected)

    def test_ledger_rules(self):
        cases = [
            (1, {"seq": 3}, "expected 2"),
            (2, {"lease_epoch": 1, "owner": "driver-1"}, "stale writer"),
            (2, {"owner": "driver-9"}, "two owners"),
            (1, {"lease_epoch": 3}, "newer than lease.json"),
            (2, {"sha256": "0" * 64}, "sha256 changed"),
            (2, {"attempt": 2}, "does not allow this src and dst"),
            (3, {"dst": "archive/scan-002.jpg"}, "does not allow this src and dst"),
            (3, {"src": "staging/run-quarantined/a3/other.jpg"}, "was not staged"),
            (3, {"ts": "2026-01-15T18:40:00Z"}, "outside the lease period"),
        ]
        for line, changes, expected in cases:
            with self.subTest(changes=changes):
                run = self.copy("run-quarantined")
                self.edit(run, "ledger.jsonl", line, **changes)
                self.assertViolation(run, expected)

    def test_write_after_release(self):
        run = self.copy("run-archived")
        self.edit(run, "ledger.jsonl", 1, ts="2026-01-15T18:10:00Z")
        self.assertViolation(run, "outside the lease period")

    def test_repeated_mutation(self):
        run = self.copy("run-archived")
        ledger = run / "ledger.jsonl"
        last = json.loads(ledger.read_text().splitlines()[-1])
        with ledger.open("a") as f:
            f.write(json.dumps({**last, "seq": 3}) + "\n")
        self.assertViolation(run, "dst was already written")
        self.assertViolation(run, "already archived or quarantined")

    def test_malformed_files(self):
        good = (FIXTURES / "run-archived" / "ledger.jsonl").read_bytes()
        cases = [
            (good[:-1], "no newline"),
            (good[:-20], "invalid JSON"),
            (good + b"\n", "invalid JSON"),
            (good + b"[]\n", "expected a JSON object"),
            (good.replace(b'"v":1', b'"v":1,"v":1'), "duplicate field"),
            (good + b"\xff\n", "cannot read"),
            (good.replace(b'"seq":1,', b""), "missing field seq"),
        ]
        for data, expected in cases:
            with self.subTest(expected=expected):
                run = self.copy("run-archived")
                (run / "ledger.jsonl").write_bytes(data)
                self.assertViolation(run, expected)

    def test_missing_files(self):
        run = self.copy("run-archived")
        (run / "lease.json").unlink()
        self.assertViolation(run, "lease.json: missing")
        (run / "ledger.jsonl").unlink()
        self.assertViolation(run, "no ledger.jsonl")

    def test_new_run_with_only_a_lease_is_valid(self):
        run = self.copy("run-archived")
        (run / "ledger.jsonl").unlink()
        self.assertEqual(validate.validate_run(run), [])

    def test_untrusted_text_is_escaped(self):
        run = self.copy("run-archived")
        self.edit(run, "ledger.jsonl", 0, src="inbox/\x1b[2J.pdf")
        self.assertNotIn("\x1b", "".join(validate.validate_run(run)))

    def test_exit_codes(self):
        bad = self.copy("run-archived")
        (bad / "lease.json").unlink()
        cases = [([str(FIXTURES / "run-archived")], 0), ([str(bad)], 1),
                 ([], 2), ([str(self.tmp / "nope")], 2)]
        for args, code in cases:
            with self.subTest(code=code), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(validate.main(args), code)


if __name__ == "__main__":
    unittest.main()
