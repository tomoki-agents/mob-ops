"""Every approved skill has a page that is quick to read: the BLUF, a short version, and maybe a diagram."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mob.harness import approved  # noqa: E402

LINES = ["Does", "Touches", "Uses", "Checked by"]


def problems(page):
    """What is wrong with the layout of this page. An empty list means it is fine."""
    found = []
    top = re.match(r"# [^\n]+\n\n\*\*BLUF:\*\* ([^\n]+)\n\n## Short version\n\n((?:- [^\n]+\n)+)", page)
    if not top:
        return ["it must start with a title, the BLUF, and then the short version"]
    bluf, short = top.groups()
    if len(re.findall(r"[.!?](?:\s|$)", bluf)) > 2 or len(bluf) > 200:
        found.append("the BLUF is longer than two short sentences")
    if re.findall(r"^- \*\*([^*]+):\*\* \S", short, flags=re.MULTILINE) != LINES or short.count("\n") != len(LINES):
        found.append(f"the short version needs exactly these lines: {', '.join(LINES)}")
    for drawing in re.findall(r"```mermaid\n(.*?)```", page, flags=re.DOTALL):
        if len(set(re.findall(r"(\w+)[\[{(]+\"", drawing))) > 7:
            found.append("the diagram has more than 7 boxes")
    return found


class SkillPagesTest(unittest.TestCase):
    def test_every_approved_skill_follows_the_layout(self):
        pages = [Path(skill.__file__).with_name("skill.md") for skill in approved.skills().values()]
        self.assertTrue(pages)
        for page in [*pages, ROOT / "skills" / "template.md"]:
            with self.subTest(page=str(page.relative_to(ROOT))):
                self.assertTrue(page.exists(), "every skill needs a skill.md; copy skills/template.md")
                self.assertEqual(problems(page.read_text(encoding="utf-8")), [])

    def test_mistakes_are_caught(self):
        good = (ROOT / "skills" / "template.md").read_text(encoding="utf-8")
        boxes = "\n".join(f'    a{n}["x"]' for n in range(8))
        for before, after, problem in (
                ("**BLUF:**", "Summary:", "start with a title, the BLUF"),
                ("in another.", "in another. And a third.", "longer than two"),
                ("- **Uses:** the tools it needs\n", "", "exactly these lines"),
                ("- **Uses:**", "- **Tools:**", "exactly these lines"),
                ('    ask["You ask"]', boxes + '\n    ask["You ask"]', "more than 7 boxes")):
            with self.subTest(problem=problem):
                self.assertIn(before, good)
                self.assertIn(problem, " ".join(problems(good.replace(before, after))))


if __name__ == "__main__":
    unittest.main()
