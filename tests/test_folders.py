"""The layers. Imports point inwards only: the harness knows the orchestration, and never the other way round."""
import ast
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob import ports  # noqa: E402
from mob.harness import approved, thread  # noqa: E402

MAY_USE = {"domain": {"domain"}, "ports": {"ports"}, "orchestration": {"orchestration", "domain", "ports"},
           "harness": {"harness", "orchestration", "domain", "ports"}}
INSIDE = ("domain", "ports", "orchestration")
# What the inside may use from Python itself. Nothing here can open a file, run a program, or reach the network.
PURE = {"datetime", "hashlib", "json", "re", "time", "typing"}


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


def outside(code):
    """The packages this code imports by name, such as Python's own."""
    found = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and not node.level:
            found.add(node.module.split(".")[0])
    return found


class FoldersTest(unittest.TestCase):
    def test_each_folder_uses_only_what_it_may(self):
        for folder, allowed in MAY_USE.items():
            files = list((ROOT / "mob" / folder).rglob("*.py"))
            self.assertTrue(files, folder)
            for file in files:
                with self.subTest(file=str(file.relative_to(ROOT))):
                    self.assertLessEqual(used(file.read_text(encoding="utf-8"), folder), allowed)

    def test_every_folder_has_a_rule(self):
        found = {folder.name for folder in (ROOT / "mob").iterdir() if folder.is_dir() and folder.name != "__pycache__"}
        self.assertEqual(found, set(MAY_USE))
        self.assertEqual([file.name for file in (ROOT / "mob").glob("*.py")], ["__init__.py"])

    def test_the_inside_cannot_touch_anything(self):
        for folder in INSIDE:
            for file in (ROOT / "mob" / folder).rglob("*.py"):
                code = file.read_text(encoding="utf-8")
                with self.subTest(file=str(file.relative_to(ROOT))):
                    self.assertLessEqual(outside(code), PURE)
                    self.assertNotIn("open(", code)

    def test_skills_do_not_know_the_mob(self):
        for file in (ROOT / "skills").rglob("*.py"):
            self.assertNotIn("mob", outside(file.read_text(encoding="utf-8")), file.name)

    def test_the_real_things_fit_the_plugs(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsInstance(thread.Thread(Path(tmp)), ports.Record)
        for name, skill in approved.skills().items():
            self.assertIsInstance(skill, ports.Skill, name)

    def test_every_way_of_importing_is_seen(self):
        for code in ("from ..harness import watch", "from .. import harness", "import mob.harness.watch",
                     "from mob.harness import watch", "from mob import harness", "def f():\n    from ..harness import watch"):
            with self.subTest(code=code):
                self.assertEqual(used(code, "domain"), {"harness"})
        self.assertEqual(used("from . import chat", "domain"), {"domain"})
        self.assertEqual(outside("import os.path\nfrom shutil import copy\nfrom . import x"), {"os", "shutil"})


if __name__ == "__main__":
    unittest.main()
