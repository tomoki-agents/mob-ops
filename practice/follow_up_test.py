#!/usr/bin/env python3
"""Does the real Navigator understand follow-ups? Usage: python3 practice/follow_up_test.py

Exit codes: 0 every request was understood, 1 at least one was not.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import chat, routing  # noqa: E402
from mob.harness import approved, model, session  # noqa: E402
from mob.harness.request import role  # noqa: E402

FOUND = "- Most recent: Asked: Where is backup.md? Looked at: find. Answer: Found: homelab/docs/backup.md."
NUMBER = "- Most recent: Asked: How much space is left? Looked at: disk. Answer: You have 881 GB free of 995 GB."
MAC = "Asked: How is my Mac doing? Looked at: disk, memory, uptime. Answer: Your Mac is performing well."
STORAGE = "Asked: What about storage? Looked at: disk. Answer: Your Mac storage is doing well."
TIME = "Asked: How long has my Mac been on? Looked at: uptime. Answer: It has been on for 6 hours."
MEMORY = "Asked: How is my memory? Looked at: memory. Answer: Your memory is fine."
ALL, DISK = session.format_note([MAC]), session.format_note([STORAGE])
BOTH, MIXED = session.format_note([MAC, STORAGE]), session.format_note([MAC, STORAGE, TIME])
NAS = session.format_note(["Asked: How much space is left on my NAS? Looked at: nas. Answer: Looks fine."])
OTHER = session.format_note([STORAGE, MAC, MEMORY])
HANDED = """# Handoff: rental to rental-2

**What we're doing:** Checking whether 300 GB of photos will fit.

**What we know**
- The disk has 882 GB free.

**Last readings**
- Disk: 882 GB free of 995 GB (89% free) [ok] (Dec 25, 22:10)
- Memory: 92% free of 64 GB [ok] (Dec 25, 22:14)

**Still open**
- Why the Mac felt slow.

**Next step:** Check the disk again after the photos are in.

Recent requests:
""" + session.format_note([MAC, MEMORY])
# (chat note, request, the checks it should pick; empty means it replies itself)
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
    # In a session that started from a handoff.
    (HANDED, "check that again", {"memory"}),
    (HANDED, "ok the photos are in, is there still room?", {"disk"}),
    (HANDED, "how long has it been on?", {"uptime"}),
    ("", "how is my Mac doing?", {"disk", "memory", "uptime"}),
    # Questions about the mob itself.
    ("", "explain the guardrails", {"guardrails"}),
    ("", "what does the critic do?", {"critic-role"}),
    ("", "what are we building next?", {"next-steps"}),
    (ALL, "explain how the whole design works", {"design"}),
    ("", "how does /roll work?", {"overview"}),
    ("", "which commands can I use?", {"overview"}),
    ("", "explain the mac check-up skill", {"mac-checkup-skill"}),
    ("", "explain the news today", set()),
    ("", "write the merge request", {"branch"}),
    ("", "draft a PR for this branch", {"branch"}),
    ("", "are my commit messages ok?", {"branch"}),
    ("", "push my branch", set()),
    # Normal questions.
    ("", "explain what a mixture of experts model is", set()),
    ("", "what can you do?", set()),
    (ALL, "give me a recipe for pancakes", set()),
    (DISK, "how does a hard disk work?", set()),
    ("", "explain what a merge request is", set()),
    # Questions about a reading need a fresh look; questions that only sound like one do not.
    (DISK, "should I be worried?", {"disk"}),
    (OTHER, "so am I good?", {"memory"}),
    (MIXED, "is that too long?", {"uptime"}),
    (DISK, "will a 50 GB game fit?", {"disk"}),
    (OTHER, "do I need more of it?", {"memory"}),
    ("", "am I running out of space?", {"disk"}),
    ("", "how much ram is free right now?", {"memory"}),
    ("", "what are the rules for the driver?", {"driver-role"}),
    ("", "how much RAM does a typical laptop have?", set()),
    (DISK, "what is an SSD?", set()),
    (OTHER, "tell me a joke", set()),
    (ALL, "how do I make my bed faster?", set()),
    ("", "how do I free up space on a Mac?", set()),
    ("", "what is a critic in reinforcement learning?", set()),
    # A cause is not known, but how things are now is.
    ("", "why is my Mac slow?", {"disk", "memory", "uptime"}),
    ("", "why did my Mac restart?", {"disk", "memory", "uptime"}),
    ("", "why is my disk filling up?", {"disk"}),
    ("", "why are Macs expensive?", set()),
    # An old reading in the chat must not be used again.
    (NUMBER, "will a 50 GB game fit?", {"disk"}),
    (NUMBER, "how full is it?", {"disk"}),
    (NUMBER, "what is an SSD?", set()),
    # Files in the approved folders.
    ("", "where is the network diagram?", {"find"}),
    ("", "which files mention tailscale?", {"find"}),
    ("", "find my backup script", {"find"}),
    ("", "what does backup.md say?", {"read"}),
    ("", "summarize the file notes.txt", {"read"}),
    (FOUND, "what does it say?", {"read"}),
    ("", "how do I find a file on a Mac?", set()),
    ("", "delete backup.md", set()),
    ("", "write me a backup script", set()),
    # Two things at once, for different helpers.
    ("", "how much disk space is left, and which files mention backups?", {"disk", "find"}),
    ("", "check my memory and tell me what notes.txt says", {"memory", "read"}),
    ("", "where is network.md, and how long has my Mac been on?", {"find", "uptime"}),
    ("", "explain the guardrails and check my disk", {"guardrails", "disk"}),
    ("", "what is RAID, and how much disk space do I have?", {"disk"}),
    ("", "check the disk and the memory", {"disk", "memory"}),
    (DISK, "what is RAID, and how is my memory?", {"memory"}),
    (ALL, "where is network.md, and is my disk ok?", {"find", "disk"}),
    (BOTH, "explain what DNS is", set()),
    # One thing, even with "and" in it.
    ("", "what is the difference between RAID 5 and RAID 6?", set()),
    ("", "give me a name for a cat and a dog", set()),
    ("", "which files mention backups and the NAS?", {"find"}),
    # The NAS, or this Mac?
    ("", "how much space is left on my NAS?", {"nas"}),
    ("", "is the NAS connected?", {"nas"}),
    ("", "will 2 TB of video fit on the NAS?", {"nas"}),
    ("", "how much space do I have on my Mac and on my NAS?", {"disk", "nas"}),
    (DISK, "and on the NAS?", {"nas"}),
    (NAS, "is that enough?", {"nas"}),
    (NAS, "and on my Mac?", {"disk"}),
    ("", "how much disk space is left?", {"disk"}),
    ("", "is there room for 300 GB of photos on my Mac?", {"disk"}),
    (NAS, "do I have enough space for a 50 GB game?", {"disk"}),
    (NAS, "can it hold another 3 TB?", {"nas"}),
    ("", "will 40 GB of files fit on a 64 GB card?", set()),
    ("", "what is a NAS?", set()),
    ("", "which NAS should I buy?", set()),
    # Close to a follow-up, but not one.
    (DISK, "how is my whole Mac doing?", {"disk", "memory", "uptime"}),
    (MIXED, "check everything again", {"disk", "memory", "uptime"}),
    (DISK, "thanks, that's great", set()),
    (DISK, "is that a good name for a cat, Luna?", set()),
]


def main():
    instructions = role("navigator")
    skills = approved.skills()
    failed = 0
    with model.server():
        for note, request, expected in CASES:
            given = chat.given(f"{routing.BEFORE}\n{note}\n\n" if note else "", request)
            reply, tokens, _ = model.ask(f"{instructions}\n---\n\n{routing.navigator_task(skills)}\n\n---\n\n{given}",
                                         routing.navigator_form(skills))
            plan = json.loads(reply)
            picked = set(routing.settle(skills, plan, note, request)[1])
            picked |= {check for _, found, _ in routing.others(skills, plan) for check in found}
            failed += picked != expected
            print(f"{'ok  ' if picked == expected else 'MISS'} {request}  ->  {', '.join(sorted(picked)) or plan['next']}"
                  f"  | {plan['meaning']} | {plan['cannot']} ({tokens} tokens)")
    print(f"{len(CASES) - failed} of {len(CASES)} understood")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
