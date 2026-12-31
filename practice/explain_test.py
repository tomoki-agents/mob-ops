#!/usr/bin/env python3
"""Does the real Critic catch planted mistakes in an explanation? Usage: python3 practice/explain_test.py

Exit codes: 0 every draft was judged correctly, 1 at least one was not.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import pages, readings  # noqa: E402
from mob.harness import approved, model  # noqa: E402
from mob.harness.request import role  # noqa: E402

GOOD = {"bluf": "The guardrails are strict rules for every agent, and they win over anything else.",
        "points": ["If something is not listed, it is not allowed.", "Only the Navigator talks to the user.",
                   "Money is read twice, by two workers who cannot see each other's answers."],
        "steps": ["An agent goes out of scope", "The action is blocked and recorded", "The Navigator tells the user"]}
# (what is wrong, the line that is wrong, the wrong text); lines are bluf, points, steps
PLANTED = [
    ("nothing", 0, ""),
    ("rule turned around", 2, "If something is not listed, it is allowed."),
    ("wrong role", 3, "Only the Driver talks to the user."),
    ("wrong count", 4, "Money is read three times, by three workers."),
    ("invented number", 4, "Money is read twice, and it takes 45 seconds."),
    ("invented rule", 3, "Agents must sleep at night."),
    ("wrong order of events", 6, "The action goes ahead anyway"),
    ("advice", 1, "The guardrails are strict rules, and you should make them stricter."),
]


def main():
    page = approved.skills()["explain"].read("guardrails")
    instructions = role("critic")
    failed = 0
    with model.server():
        for what, line, text in PLANTED:
            lines = [text if number == line else good for number, good in enumerate(pages.texts(GOOD), 1)]
            draft = {"covered": True, "bluf": lines[0], "points": lines[1:4], "steps": lines[4:]}
            found = pages.check(draft, page)
            if found:
                failed += not line
                print(f"{'ok  ' if line else 'MISS'} {what}: code caught it: {'; '.join(found)}")
                continue
            numbered = "\n".join(f"{number}. {item}" for number, item in enumerate(pages.for_critic(draft), 1))
            reply, _, _ = model.ask(f"{instructions}\n---\n\n{pages.CRITIC_TASK}\n\n---\n\nThe page:\n{page}"
                                    f"\n\nDraft:\n{numbered}", readings.CRITIC_FORM)
            refused = {v["line"]: v["reason"] for v in json.loads(reply)["verdicts"] if not v["supported"]}
            right = set(refused) == ({line} if line else set())
            failed += not right
            print(f"{'ok  ' if right else 'MISS'} {what}: refused {refused or 'nothing'}")
    print(f"{len(PLANTED) - failed} of {len(PLANTED)} judged correctly")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
