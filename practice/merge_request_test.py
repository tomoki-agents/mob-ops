#!/usr/bin/env python3
"""Does the real Critic catch planted mistakes in a merge request? Usage: python3 practice/merge_request_test.py

Exit codes: 0 every draft was judged correctly, 1 at least one was not.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import readings  # noqa: E402
from mob.harness import approved, model  # noqa: E402
from mob.harness.request import role  # noqa: E402

# A made-up branch.
BRANCH = """Commit subjects:
- feat: remind me when a plant needs water

Commit messages in full:
feat: remind me when a plant needs water
Shows a reminder below 20 percent. Trade-off: it only checks when you run it.

Files:
 plants.py | 6 ++++++

Changes:
+LOW = 20
+def remind(plant):
+    if plant.soil < LOW:
+        print(f"{plant.name} needs water")
+# used by: plants --check"""
GOOD = {"title": "feat: remind me when a plant needs water",
        "background": "You had to look at each plant yourself. Now it tells you which ones are dry.",
        "scenario": "A dry plant", "given": "a plant's soil is below 20 percent", "when": "I run plants --check",
        "then": "I see that the plant needs water", "and_also": ""}
# (what is wrong, the line that is wrong, the change); lines are title, background, scenario, given, when, then, and
PLANTED = [
    ("nothing", 0, {}),
    ("wrong result", 6, {"then": "the plant is watered for me"}),
    ("wrong command", 5, {"when": "I run plants --water"}),
    ("turned around", 4, {"given": "a plant's soil is above 20 percent"}),
    ("invented number", 4, {"given": "a plant's soil is below 35 percent"}),
    ("invented feature", 7, {"and_also": "I get an email about it"}),
    ("wrong title", 1, {"title": "feat: delete plants that are dry"}),
    ("false claim", 2, {"background": "Plants died. Now it checks them every hour on its own."}),
]


def main():
    writer = approved.skills()["merge-request"].WRITER
    instructions = role("critic")
    failed = 0
    with model.server():
        for what, line, change in PLANTED:
            draft = {**GOOD, **change}
            found = writer.check(draft, BRANCH)
            if found:
                failed += not line
                print(f"{'ok  ' if line else 'MISS'} {what}: code caught it: {'; '.join(found)}")
                continue
            numbered = "\n".join(f"{number}. {item}" for number, item in enumerate(writer.for_critic(draft), 1))
            reply, _, _ = model.ask(f"{instructions}\n---\n\n{writer.CRITIC_TASK}\n\n---\n\n{writer.LABEL}:\n{BRANCH}"
                                    f"\n\nDraft:\n{numbered}", readings.CRITIC_FORM)
            refused = {v["line"]: v["reason"] for v in json.loads(reply)["verdicts"] if not v["supported"]}
            # Refusing the scenario name along with the wrong line is fair: they belong together.
            right = not refused if not line else line in refused and set(refused) <= {line, 3}
            failed += not right
            print(f"{'ok  ' if right else 'MISS'} {what}: refused {refused or 'nothing'}")
    print(f"{len(PLANTED) - failed} of {len(PLANTED)} judged correctly")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
