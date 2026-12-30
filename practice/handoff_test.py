#!/usr/bin/env python3
"""Does a real handoff keep what matters? Usage: python3 practice/handoff_test.py

Exit codes: 0 every planted detail survived, 1 something was lost or could not be trusted.
"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.engine import model  # noqa: E402
from mob.session import handoff, session  # noqa: E402

FINE = "Asked: {} Looked at: {}. Answer: {}"
SLOW = " Could not do: I can't explain why something is slow."
# (name, [(what the user said, what came of it)], {what must survive: a pattern that shows it did})
CHATS = [
    ("photos", [
        ("I'm importing 300 GB of photos this weekend, do I have room?", FINE.format("Is there room for 300 GB?", "disk", "You have 882 GB free.")),
        ("how is my memory?", FINE.format("How is my memory?", "memory", "Your memory is fine.")),
        ("why was it so slow yesterday?", FINE.format("Why was my Mac slow yesterday?", "disk, memory, uptime", "Your Mac looks fine.") + SLOW),
        ("check the disk again", FINE.format("Check the disk again.", "disk", "You have 882 GB free.")),
        ("thanks", "Asked: The user says thanks. Answer: not something I can do yet."),
    ], {"the 300 GB photo plan": r"300 GB", "the weekend": r"weekend", "the slow question": r"slow"}),
    ("limits", [
        ("don't restart this Mac before Friday, I have a render running", "Asked: Do not restart before Friday. Answer: I can't restart your Mac."),
        ("how long has it been on?", FINE.format("How long has my Mac been on?", "uptime", "It has been on for 6 hours.")),
        ("I get nervous when there's less than 100 GB free. how much is left?", FINE.format("How much disk space is left?", "disk", "You have 882 GB free.")),
        ("can you email me if that happens?", "Asked: Email me when space is low. Answer: I can't send emails yet."),
        ("ok and memory?", FINE.format("How is my memory?", "memory", "Your memory is fine.")),
    ], {"no restart before Friday": r"Friday", "the render": r"render", "the 100 GB worry": r"100 GB", "the email wish": r"e-?mail"}),
]

# (chat, the user's correction, patterns the new draft must have, patterns it must not have)
CORRECTIONS = [
    ("photos", "the photos are cancelled, it's 500 GB of video on Monday", [r"500 GB", r"Monday", r"slow"], [r"300 GB", r"weekend"]),
    ("limits", "the render is done, so forget about Friday", [r"100 GB", r"e-?mail"], [r"don't restart", r"before Friday"]),
]


def main():
    lost = 0
    with tempfile.TemporaryDirectory() as tmp, model.server():
        for name, chat, needed in CHATS:
            old = session.Session(Path(tmp), name)
            old.create()
            for number, (said, result) in enumerate(chat, 1):
                old.add("you", said)
                old.add("thread", f"{9000 + number}")
                old.add("memory", result)
            new = handoff.create(old, lambda who, said: None)
            text = new.handoff()
            print(f"===== {name}")
            if "couldn't write a summary" in text:
                lost += 1
                print("LOST  the model's handoff could not be trusted")
            needed = {**needed, "a real next step": r"Next step:\*\* (?!Nothing planned)\w"}
            for what, pattern in needed.items():
                kept = re.search(pattern, text, re.IGNORECASE)
                lost += not kept
                print(f"{'kept' if kept else 'LOST'}  {what}")
            for _, correction, wanted, unwanted in (item for item in CORRECTIONS if item[0] == name):
                print(f"-- correction: {correction}\n{handoff.correct(new, correction, lambda who, said: None)}")
                draft = str(handoff.load(new)["draft"])
                for pattern, want in [(p, True) for p in wanted] + [(p, False) for p in unwanted]:
                    right = bool(re.search(pattern, draft, re.IGNORECASE)) == want
                    lost += not right
                    print(f"{'ok  ' if right else 'WRONG'}  {'still has' if want else 'dropped'} {pattern}")
    print("Nothing important was lost." if not lost else f"{lost} lost")
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
