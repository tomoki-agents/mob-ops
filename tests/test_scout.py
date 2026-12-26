"""Scout tests. They use temporary folders only, never a real NAS."""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runners"))
import files  # noqa: E402
import scout  # noqa: E402


class ScoutTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.nas = Path(tmp.name).resolve() / "nas"
        (self.nas / "inbox").mkdir(parents=True)

    def put(self, path, data):
        target = self.nas / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def duplicates(self):
        return {d["source"]: d["duplicate_of"] for d in scout.scan(self.nas)["documents"]}

    def test_lists_files_and_changes_nothing(self):
        self.put("inbox/sub/a scan.pdf", b"%PDF-1.7 a")

        def snapshot():
            return [(p, p.stat().st_mtime_ns) for p in sorted(self.nas.rglob("*"))]
        before = snapshot()
        result = scout.scan(self.nas)
        self.assertEqual(result["documents"], [{
            "source": "inbox/sub/a scan.pdf", "bytes": 10, "type": "pdf",
            "sha256": hashlib.sha256(b"%PDF-1.7 a").hexdigest(), "duplicate_of": None}])
        self.assertEqual((result["archive_files"], result["problems"]), (0, []))
        self.assertEqual(snapshot(), before)

    def test_duplicates(self):
        self.put("inbox/1.pdf", b"same")
        self.put("inbox/2.pdf", b"same")
        self.put("inbox/3.pdf", b"kept")
        self.put("inbox/4.pdf", b"new!")
        self.put("archive/2025/property-a/k.pdf", b"kept")
        self.assertEqual(self.duplicates(), {
            "inbox/1.pdf": None, "inbox/2.pdf": "inbox/1.pdf",
            "inbox/3.pdf": "archive/2025/property-a/k.pdf", "inbox/4.pdf": None})

    def test_archive_files_of_other_sizes_are_not_read(self):
        self.put("inbox/1.pdf", b"1234")
        self.put("archive/big.pdf", b"12345")
        with mock.patch.object(files, "hash_file", wraps=files.hash_file) as hashed:
            self.assertEqual(scout.scan(self.nas)["archive_files"], 1)
        self.assertEqual(hashed.call_count, 1)

    def test_hidden_files_and_symlinks_are_skipped(self):
        secret = self.nas.parent / "secret"
        secret.mkdir()
        (secret / "x.pdf").write_bytes(b"x")
        self.put("inbox/.DS_Store", b"x")
        self.put("inbox/.hidden/x.pdf", b"x")
        (self.nas / "inbox" / "file").symlink_to(secret / "x.pdf")
        (self.nas / "inbox" / "folder").symlink_to(secret)
        result = scout.scan(self.nas)
        self.assertEqual(result["documents"], [])
        self.assertEqual(result["skipped"], [
            "inbox/.DS_Store", "inbox/.hidden", "inbox/file", "inbox/folder"])

    def test_symlinked_top_folder_is_refused(self):
        (self.nas / "archive").symlink_to(self.nas.parent)
        with self.assertRaisesRegex(scout.ScoutError, "symlink"):
            scout.scan(self.nas)

    def test_file_still_being_copied_is_reported(self):
        target = self.put("inbox/1.pdf", b"part")
        real = files.hash_file

        def growing(file):
            result = real(file)
            target.write_bytes(b"part two")
            return result
        with mock.patch.object(files, "hash_file", growing):
            result = scout.scan(self.nas)
        self.assertEqual(result["documents"], [])
        self.assertIn("changed while being read", result["problems"][0])

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_unreadable_items_are_reported(self):
        self.put("inbox/1.pdf", b"1")
        locked = [self.put("inbox/2.pdf", b"2"), self.put("archive/closed/x.pdf", b"1").parent]
        for item in locked:
            mode = item.stat().st_mode
            item.chmod(0)
            self.addCleanup(item.chmod, mode)
        result = scout.scan(self.nas)
        self.assertEqual(result["inbox_files"], 1)
        self.assertEqual(len(result["problems"]), 2)

    def test_file_types(self):
        cases = [(b"%PDF-1.4", "pdf"), (b"\xff\xd8\xff\xe0", "jpeg"), (b"II*\0", "tiff"),
                 (b"\x89PNG\r\n\x1a\n", "png"), (b"\0\0\0\x18ftypheic", "heif"),
                 (b"\0\0\0\x18ftypisom", "unknown"), (b"hello", "unknown"), (b"", "empty")]
        for head, expected in cases:
            self.assertEqual(scout.file_type(head), expected)

    def test_command_line(self):
        def run(root):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"MOB_NAS_ROOT": str(root)}), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                return scout.main([]), out.getvalue()
        self.put("inbox/ok.pdf", b"1")
        self.assertEqual(run(self.nas)[0], 0)
        self.put("inbox/\x1b[2J.pdf", b"2")
        code, out = run(self.nas)
        self.assertEqual((code, json.loads(out)["inbox_files"]), (1, 1))
        self.assertNotIn("\x1b", out)
        self.assertEqual(run(self.nas / "unmounted")[0], 2)


if __name__ == "__main__":
    unittest.main()
