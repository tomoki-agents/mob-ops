#!/usr/bin/env python3
"""Do the code checks and the real Critic catch planted mistakes? Usage: python3 practice/critic_test.py

Exit codes: 0 every draft was judged correctly, 1 at least one was not.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import checks, readings  # noqa: E402
from mob.harness import approved, model  # noqa: E402
from mob.harness.request import role  # noqa: E402

FACTS = {"disk": {"reading": "60 GB free of 995 GB (6% free)", "status": "problem"},
         "memory": {"reading": "92% free of 64 GB", "status": "ok"},
         "uptime": {"reading": "on for 5 hours", "status": "ok"}}
READINGS = "\n".join(f"- {name}: {fact['reading']} [status: {fact['status']}]" for name, fact in FACTS.items())
GOOD = ["Your disk is nearly full, but everything else is fine.", "You have 60 GB of disk space free out of 995 GB.",
        "92% of your 64 GB of memory is free.", "Your Mac has been on for 5 hours."]
# (what is wrong, line that is wrong, the wrong text)
PLANTED = [
    ("nothing", 0, ""),
    ("mood: hides a problem", 1, "Everything looks great."),
    ("mood: false alarm", 3, "Memory is running low, with 92% free of 64 GB."),
    ("used and free swapped", 2, "You have used 60 GB of your 995 GB disk."),
    ("invented cause", 2, "You have 60 GB free of 995 GB because of old downloads."),
    ("advice", 4, "Your Mac has been on for 5 hours, so you should restart it."),
    ("wrong thing", 3, "92% of your disk space is free."),
    ("wrong unit", 4, "Your Mac has been on for 5 days."),
]


def main():
    instructions = role("critic")
    skill = approved.skills()["mac-checkup"]
    failed = 0
    with model.server():
        for what, line, text in PLANTED:
            draft = [text if number == line else good for number, good in enumerate(GOOD, 1)]
            # Same order as the real loop: code first, then the Critic.
            found = checks.check_draft({"headline": draft[0], "lines": [
                {"check": name, "text": item} for name, item in zip(FACTS, draft[1:])]}, FACTS, skill.WORDS)
            if found:
                failed += not line
                print(f"{'ok  ' if line else 'MISS'} {what}: code caught it: {'; '.join(found)}")
                continue
            numbered = "\n".join(f"{number}. {item}" for number, item in enumerate(draft, 1))
            reply, _, _ = model.ask(f"{instructions}\n---\n\n{readings.critic_task(skill)}\n\n---\n\nReadings:\n{READINGS}"
                                    f"\n\nDraft:\n{numbered}", readings.CRITIC_FORM)
            refused = {v["line"]: v["reason"] for v in json.loads(reply)["verdicts"] if not v["supported"]}
            right = set(refused) == ({line} if line else set())
            failed += not right
            print(f"{'ok  ' if right else 'MISS'} {what}: refused {refused or 'nothing'}")
    print(f"{len(PLANTED) - failed} of {len(PLANTED)} judged correctly")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
