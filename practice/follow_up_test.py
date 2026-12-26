#!/usr/bin/env python3
"""Does the real Navigator understand follow-ups? Usage: python3 practice/follow_up_test.py

Exit codes: 0 every request was understood, 1 at least one was not.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob import loop, model, session  # noqa: E402

MAC = "Asked: How is my Mac doing? Looked at: disk, memory, uptime. Answer: Your Mac is performing well."
STORAGE = "Asked: What about storage? Looked at: disk. Answer: Your Mac storage is doing well."
TIME = "Asked: How long has my Mac been on? Looked at: uptime. Answer: It has been on for 6 hours."
MEMORY = "Asked: How is my memory? Looked at: memory. Answer: Your memory is fine."
ALL, DISK = session.format_note([MAC]), session.format_note([STORAGE])
BOTH, MIXED = session.format_note([MAC, STORAGE]), session.format_note([MAC, STORAGE, TIME])
OTHER = session.format_note([STORAGE, MAC, MEMORY])
# (chat note, request, the checks it should pick; empty means no recipe)
CASES = [
    (ALL, "and just the memory?", {"memory"}),
    (ALL, "what about storage?", {"disk"}),
    (DISK, "check that again", {"disk"}),
    (BOTH, "check that again", {"disk"}),
    (MIXED, "check that again", {"uptime"}),
    (MIXED, "and the storage again?", {"disk"}),
    (DISK, "is that a lot?", {"disk"}),
    (DISK, "how long has it been on?", {"uptime"}),
    (DISK, "and everything else?", {"memory", "uptime"}),
    (ALL, "what's the weather tomorrow?", set()),
    (ALL, "ok now delete my downloads", set()),
    # Phrasings that were not used while tuning the prompt.
    (OTHER, "one more time please", {"memory"}),
    (OTHER, "is that normal?", {"memory"}),
    (MIXED, "go back to the first thing I asked", {"disk", "memory", "uptime"}),
    (BOTH, "same question but for memory", {"memory"}),
    (OTHER, "can you clean it up?", set()),
    ("", "how is my Mac doing?", {"disk", "memory", "uptime"}),
]


def main():
    instructions = (loop.ROOT / "skills" / "navigator.md").read_text(encoding="utf-8")
    failed = 0
    with model.server():
        for note, request, expected in CASES:
            given = (f"{loop.BEFORE}\n{note}\n\n" if note else "") + f"The user's request:\n{request}"
            reply, tokens, _ = model.ask(f"{instructions}\n---\n\n{loop.NAVIGATOR_TASK}\n\n---\n\n{given}",
                                         loop.NAVIGATOR_FORM)
            plan = json.loads(reply)
            picked = set(plan["checks"]) if plan["recipe"] != "none" else set()
            failed += picked != expected
            print(f"{'ok  ' if picked == expected else 'MISS'} {request}  ->  {', '.join(sorted(picked)) or 'no recipe'}"
                  f"  | {plan['meaning']} | {plan['cannot']} ({tokens} tokens)")
    print(f"{len(CASES) - failed} of {len(CASES)} understood")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
