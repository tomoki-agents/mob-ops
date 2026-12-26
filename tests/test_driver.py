"""Lease and staging tests. They use temporary folders only, never a real NAS."""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runners"))
import driver  # noqa: E402
import lease as leases  # noqa: E402
import validate  # noqa: E402

DATA = b"synthetic receipt\n"
SHA = hashlib.sha256(DATA).hexdigest()


class Clock:
    def __init__(self):
        self.time = datetime(2026, 1, 15, 18, 0, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.time

    def tick(self, seconds):
        self.time += timedelta(seconds=seconds)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.nas = self.tmp / "nas"
        self.run_dir = self.tmp / "runs" / "run-1"
        (self.nas / "inbox").mkdir(parents=True)
        self.run_dir.mkdir(parents=True)
        self.source = self.nas / "inbox" / "scan.pdf"
        self.source.write_bytes(DATA)
        self.staged = self.nas / "staging" / "run-1" / "a1" / "scan.pdf"
        self.clock = Clock()

    def acquire(self, owner="driver-1", ttl=900):
        return leases.acquire(self.run_dir, owner, ttl, self.clock)

    def stage(self, **changes):
        args = {"owner": "driver-1", "epoch": 1, "bead_id": "receipt-1", "attempt": 1,
                "src": "inbox/scan.pdf", "sha256": SHA, "now": self.clock, **changes}
        return driver.stage(self.nas, self.run_dir, **args)

    def lines(self, name):
        file = self.run_dir / name
        return [json.loads(x) for x in file.read_text().splitlines()] if file.exists() else []

    def assertValid(self):
        self.assertEqual(validate.validate_run(self.run_dir), [])

    def assertNoPartials(self):
        self.assertEqual(list(self.nas.rglob("*.partial")), [])

    def assertFails(self, reason, **changes):
        with self.assertRaises(driver.AttemptFailed) as caught:
            self.stage(**changes)
        self.assertEqual(caught.exception.reason, reason)
        self.assertEqual(self.lines("rejected.jsonl")[-1]["reason"], reason)
        self.assertEqual(self.source.read_bytes(), DATA)
        self.assertNoPartials()


class LeaseTest(Base):
    def test_lifecycle(self):
        self.assertEqual(self.acquire()["epoch"], 1)
        self.clock.tick(600)
        renewed = leases.renew(self.run_dir, "driver-1", 1, 900, self.clock)
        self.assertEqual((renewed["epoch"], renewed["expires_at"]), (1, "2026-01-15T18:25:00Z"))
        leases.release(self.run_dir, "driver-1", 1, self.clock)
        self.assertEqual(self.acquire("driver-2")["epoch"], 2)
        self.assertValid()

    def test_live_lease_blocks_everyone(self):
        self.acquire()
        self.clock.tick(899)
        for owner in ("driver-1", "driver-2"):
            with self.assertRaisesRegex(leases.LeaseError, "held by"):
                self.acquire(owner)

    def test_expired_lease_can_be_taken_but_not_renewed(self):
        self.acquire()
        self.clock.tick(900)
        with self.assertRaises(leases.LeaseLost):
            leases.renew(self.run_dir, "driver-1", 1, 900, self.clock)
        self.assertEqual(self.acquire("driver-2")["epoch"], 2)
        for action in (lambda: leases.release(self.run_dir, "driver-1", 1, self.clock),
                       lambda: leases.renew(self.run_dir, "driver-2", 1, 900, self.clock)):
            with self.assertRaises(leases.LeaseLost):
                action()

    def test_renew_never_shortens(self):
        self.acquire()
        renewed = leases.renew(self.run_dir, "driver-1", 1, 10, self.clock)
        self.assertEqual(renewed["expires_at"], "2026-01-15T18:15:00Z")

    def test_untrustworthy_state_is_refused(self):
        (self.run_dir / "lease.json").write_text("{")
        with self.assertRaisesRegex(leases.LeaseError, "invalid JSON"):
            self.acquire()
        (self.run_dir / "lease.json").unlink()
        (self.run_dir / "ledger.jsonl").write_text("{}\n")
        with self.assertRaisesRegex(leases.LeaseError, "missing"):
            self.acquire()

    def test_only_one_of_many_wins(self):
        won, barrier = [], threading.Barrier(8)

        def attempt(number):
            barrier.wait()
            with contextlib.suppress(leases.LeaseError):
                won.append(self.acquire(f"driver-{number}"))
        threads = [threading.Thread(target=attempt, args=(n,)) for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(won), 1)
        self.assertEqual(leases.read(self.run_dir), won[0])


class StageTest(Base):
    def test_stage_copies_and_logs(self):
        self.acquire()
        record = self.stage()
        self.assertEqual(self.staged.read_bytes(), DATA)
        self.assertEqual(self.source.read_bytes(), DATA)
        self.assertEqual((record["seq"], record["bytes"]), (1, len(DATA)))
        self.assertEqual(self.lines("ledger.jsonl"), [record])
        self.assertNoPartials()
        self.assertValid()

    def test_repeat_is_a_no_op(self):
        self.acquire()
        self.assertEqual(self.stage(), self.stage())
        self.assertEqual(len(self.lines("ledger.jsonl")), 1)

    def test_same_name_in_two_inbox_folders(self):
        self.acquire()
        for folder in ("a", "b"):
            (self.nas / "inbox" / folder).mkdir()
            (self.nas / "inbox" / folder / "scan.pdf").write_bytes(DATA)
            self.stage(bead_id=f"receipt-{folder}", src=f"inbox/{folder}/scan.pdf")
        self.assertEqual(len(self.lines("ledger.jsonl")), 2)
        self.assertValid()

    def test_crash_between_file_and_ledger(self):
        self.acquire()
        with mock.patch.object(driver, "append_line", side_effect=OSError("crash")):
            with self.assertRaises(OSError):
                self.stage()
        self.assertTrue(self.staged.exists())
        self.assertEqual(self.lines("ledger.jsonl"), [])
        self.clock.tick(900)
        self.acquire("driver-2")
        self.assertEqual(self.stage(owner="driver-2", epoch=2)["lease_epoch"], 2)
        self.assertValid()

    def test_takeover_during_copy(self):
        self.acquire()
        real = driver.copy_file

        def slow(src, temp):
            result = real(src, temp)
            self.clock.tick(900)
            self.acquire("driver-2")
            return result
        with mock.patch.object(driver, "copy_file", slow):
            self.assertFails("lease_lost")
        self.assertFalse(self.staged.exists())
        self.assertEqual(self.lines("ledger.jsonl"), [])
        self.assertValid()

    def test_expiry_while_hashing_is_not_logged(self):
        self.acquire()
        real = driver.hash_file

        def slow(file):
            self.clock.tick(900)
            return real(file)
        with mock.patch.object(driver, "hash_file", slow):
            self.assertFails("lease_lost")
        self.assertEqual(self.lines("ledger.jsonl"), [])

    def test_wrong_source_hash(self):
        self.acquire()
        self.assertFails("hash_mismatch", sha256="0" * 64)
        self.assertFalse(self.staged.exists())

    def test_existing_different_file_is_kept(self):
        self.acquire()
        self.staged.parent.mkdir(parents=True)
        self.staged.write_bytes(b"other")
        self.assertFails("hash_mismatch")
        self.assertEqual(self.staged.read_bytes(), b"other")

    def test_paths_outside_the_allowlist(self):
        secret = self.tmp / "secret.pdf"
        secret.write_bytes(DATA)
        (self.nas / "inbox" / "link.pdf").symlink_to(secret)
        self.acquire()
        cases = ["inbox/link.pdf", "inbox/../../secret.pdf", str(secret), "archive/x.pdf"]
        for number, src in enumerate(cases):
            with self.subTest(src=src):
                self.assertFails("path_denied", src=src, bead_id=f"receipt-{number}")
        self.assertFalse((self.nas / "staging").exists())

    def test_staging_symlink_is_refused(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.nas / "staging").symlink_to(outside)
        self.acquire()
        self.assertFails("path_denied")
        self.assertEqual(list(outside.iterdir()), [])

    def test_retries_are_bounded_and_in_order(self):
        self.acquire()
        with self.assertRaisesRegex(driver.DriverError, "next is 1"):
            self.stage(attempt=2)
        for attempt in (1, 2, 3):
            self.assertFails("hash_mismatch", attempt=attempt, sha256="0" * 64)
        for attempt in (3, 4):
            with self.assertRaises(driver.DriverError):
                self.stage(attempt=attempt)
        self.assertEqual(len(self.lines("rejected.jsonl")), 3)
        self.assertValid()

    def test_damaged_ledger_blocks_writes(self):
        self.acquire()
        self.stage()
        ledger = self.run_dir / "ledger.jsonl"
        ledger.write_bytes(ledger.read_bytes()[:-5])
        before = ledger.read_bytes()
        with self.assertRaises(driver.DriverError):
            self.stage(bead_id="receipt-2")
        self.assertEqual(ledger.read_bytes(), before)

    def test_unmounted_share_does_not_use_an_attempt(self):
        self.acquire()
        (self.nas / "inbox").rename(self.tmp / "away")
        with self.assertRaisesRegex(driver.DriverError, "mounted"):
            self.stage()
        self.assertEqual(self.lines("rejected.jsonl"), [])
        self.assertFalse((self.nas / "staging").exists())

    def test_command_line(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                return driver.main([args[0], str(self.run_dir), *args[1:]]), out.getvalue()
        me = ("--owner", "driver-1", "--epoch", "1")
        with mock.patch.dict(os.environ, {"MOB_NAS_ROOT": str(self.nas)}):
            code, out = run("acquire", "--owner", "driver-1")
            self.assertEqual((code, json.loads(out)["epoch"]), (0, 1))
            self.assertEqual(run("acquire", "--owner", "driver-2")[0], 1)
            self.assertEqual(run("stage", *me, "--bead", "receipt-1", "--attempt", "1",
                                 "--src", "inbox/scan.pdf", "--sha256", SHA)[0], 0)
            self.assertEqual(run("renew", *me)[0], 0)
            self.assertEqual(run("release", *me)[0], 0)
        self.assertValid()


if __name__ == "__main__":
    unittest.main()
