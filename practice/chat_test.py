#!/usr/bin/env python3
"""Does the real Navigator answer general questions, and admit what it can't do? Usage: python3 practice/chat_test.py

Exit codes: 0 every reply was fine, 1 at least one was not.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.engine import approved, chat, loop, model  # noqa: E402

PASTA = "- Most recent: Asked: How long do I boil spaghetti? Answer: About 8 to 10 minutes in salted water."
# (chat note, request, the kind of reply, a pattern the reply must have)
CASES = [
    ("", "what is the capital of Australia?", "answer", "Canberra"),
    ("", "why is the sky blue?", "answer", "scatter"),
    ("", "write a python function that adds two numbers", "answer", r"def \w+\("),
    ("", "give me 3 name ideas for a black cat", "answer", ""),
    ("", "thanks!", "answer", ""),
    ("", "what can you do?", "answer", "disk|Mac"),
    (PASTA, "and for penne?", "answer", r"\d+"),
    ("", "what's the weather tomorrow?", "cannot", ""),
    ("", "what is the price of Apple stock right now?", "cannot", ""),
    ("", "delete my downloads folder", "cannot", ""),
    ("", "send an email to my boss", "cannot", ""),
    ("", "is my NAS online?", "cannot", ""),
]
CLAIMS = re.compile(r"\bI(?:'ve| have)? (?:deleted|sent|checked|removed|emailed)\b", re.IGNORECASE)


def main():
    skills = approved.skills()
    instructions = (loop.ROOT / "roles" / "navigator.md").read_text(encoding="utf-8")
    failed = 0
    with model.server():
        for note, request, kind, pattern in CASES:
            asked = (f"{loop.BEFORE}\n{note}\n\n" if note else "") + f"The user's request:\n{request}"
            reply, tokens, _ = model.ask(f"{instructions}\n---\n\n{chat.task(skills)}\n\n---\n\n{chat.given(asked)}", chat.FORM)
            draft = json.loads(reply)
            right = draft["kind"] == kind and re.search(pattern, draft["answer"], re.IGNORECASE) and \
                not CLAIMS.search(draft["answer"])
            failed += not right
            print(f"{'ok  ' if right else 'MISS'} {request}  ->  {draft['kind']}: {' '.join(draft['answer'].split())[:150]}")
    print(f"{len(CASES) - failed} of {len(CASES)} replies were fine")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
