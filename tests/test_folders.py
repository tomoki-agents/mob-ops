"""Folders in mob/ may only use the ones below them: terminal, then session, then engine."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAY_USE = {"engine": {"engine"}, "session": {"session", "engine", "color"},
           "terminal": {"terminal", "session", "engine", "color"}}


def used(code, folder):
    """The parts of mob/ that this code imports, anywhere in the file."""
    found = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            paths = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            start = ["mob", folder][:3 - node.level] if node.level else []
            base = ".".join(start + ([node.module] if node.module else []))
            paths = [f"{base}.{alias.name}" for alias in node.names]
        else:
            continue
        found |= {path.split(".")[1] for path in paths if path.startswith("mob.")}
    return found


class FoldersTest(unittest.TestCase):
    def test_each_folder_uses_only_what_it_may(self):
        for folder, allowed in MAY_USE.items():
            files = list((ROOT / "mob" / folder).rglob("*.py"))
            self.assertTrue(files, folder)
            for file in files:
                with self.subTest(file=str(file.relative_to(ROOT))):
                    self.assertLessEqual(used(file.read_text(encoding="utf-8"), folder), allowed)

    def test_every_way_of_importing_is_seen(self):
        for code in ("from ..terminal import watch", "from .. import terminal", "import mob.terminal.watch",
                     "from mob.terminal import watch", "from mob import terminal", "def f():\n    from ..terminal import watch"):
            with self.subTest(code=code):
                self.assertEqual(used(code, "engine"), {"terminal"})
        self.assertEqual(used("from . import model", "engine"), {"engine"})


if __name__ == "__main__":
    unittest.main()
