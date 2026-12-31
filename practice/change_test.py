#!/usr/bin/env python3
"""Does the real Driver change a draft the way it was asked, and keep the rest? Usage: python3 practice/change_test.py

Exit codes: 0 every change was fine, 1 at least one was not.
"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.harness import model, request  # noqa: E402
from mob.orchestration import job as jobs  # noqa: E402

DRAFT = """How to name your kitten

Watch your kitten for a few days first. A calm kitten may suit a soft name like Willow, and a wild one may suit Turbo.

Looks can help too. Ginger fits an orange kitten, and Onyx fits a black one.

Food names are popular. Mochi and Biscuit are easy to say.

Keep the name short, with one or two syllables. Say it out loud ten times. If it sounds like a command, such as 'no', pick another one."""


def words(text):
    return len(text.split())


def same(text):
    """How many of the old sentences are still there, word for word. There are 10."""
    return sum(sentence in " ".join(text.split()) for sentence in re.split(r"(?<=[.])\s+", " ".join(DRAFT.split())))


# (what the user says, what must be true of the new text)
CASES = [
    ("make it shorter", lambda new: words(new) < words(DRAFT) * 0.85 and "syllables" in new),
    ("add a part about names from mythology", lambda new: re.search("myth", new, re.I) and "Mochi" in new and "Onyx" in new),
    ("remove the part about food", lambda new: "Mochi" not in new and "Onyx" in new and "Turbo" in new),
    ("turn the tips into a list", lambda new: len(re.findall(r"^\s*(?:[-*\u2022]|\d+\.) ", new, re.M)) >= 3 and "syllables" in new),
    ("change the title to 'Kitten Names 101'", lambda new: new.startswith("Kitten Names 101") and "Mochi" in new),
    ("replace Turbo with Rocket", lambda new: "Rocket" in new and "Turbo" not in new and "Willow" in new),
    ("rewrite it for a six year old", lambda new: "Mochi" in new and "Onyx" in new and "\n\n" in new and same(new) <= 3),
    ("make it more formal", lambda new: "Onyx" in new and "\n\n" in new and same(new) <= 3),
]


def main():
    failed = 0
    with model.server(), tempfile.TemporaryDirectory() as home:
        for wish, fine in CASES:
            job = {"request": "write a guide to naming kittens", "goal": "A guide to naming kittens.", "found": [], "corrections": [],
                   "unknown": [], "draft": DRAFT}
            _, mob = request.work(Path(home), lambda mob: mob.guard(wish, lambda: jobs.change_draft(mob, job, wish)),
                                  lambda who, text: None, lambda number: None)
            right = job["draft"] != DRAFT and fine(job["draft"])
            failed += not right
            print(f"{'ok  ' if right else 'MISS'} {wish}  ({words(DRAFT)} to {words(job['draft'])} words, {mob.calls} calls, {mob.tokens} tokens)")
            if not right or "-v" in sys.argv:
                print(job["draft"] + "\n")
    print(f"{len(CASES) - failed} of {len(CASES)} changes were fine")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
