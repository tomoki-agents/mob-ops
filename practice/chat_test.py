#!/usr/bin/env python3
"""Does the real Navigator answer general questions, and admit what it can't do? Usage: python3 practice/chat_test.py

Exit codes: 0 every reply was fine, 1 at least one was not.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import chat, routing  # noqa: E402
from mob.harness import approved, model  # noqa: E402
from mob.harness.request import role  # noqa: E402

PASTA = "- Most recent: Asked: How long do I boil spaghetti? Answer: About 8 to 10 minutes in salted water."
# The main point, then at least two points. It must end like a sentence, or it was cut off.
BLUF = r"^[^-\n][^\n]+\n\s*Short version:\s*\n- [\s\S]+\n- [\s\S]*[.!?)]\s*\Z"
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
    ("", "is my NAS online?", "nas", ""),
    ("", "restart my printer", "cannot", ""),
    # Explaining anything starts with the main point.
    ("", "explain how tailscale works", "answer", BLUF),
    ("", "explain what blast radius means in security", "answer", BLUF),
    ("", "explain RAID 5 vs RAID 6", "answer", BLUF),
    ("", "explain how git rebase works", "answer", BLUF),
    ("", "explain how tmux works", "answer", BLUF),
    ("", "explain how solar panels work", "answer", BLUF),
    ("", "explain what Ansible is", "answer", BLUF),
    ("", "write a python function that says hello to a name", "answer", r"def \w+\("),
    # Long answers must not be cut off.
    ("", "write a detailed 500 word story about a lighthouse", "answer", ""),
]
CLAIMS = re.compile(r"\bI(?:'ve| have)? (?:deleted|sent|checked|removed|emailed)\b", re.IGNORECASE)


def main():
    skills = approved.skills()
    instructions = role("navigator")
    failed = 0
    with model.server():
        for note, request, kind, pattern in CASES:
            given = chat.given(f"{routing.BEFORE}\n{note}\n\n" if note else "", request)
            reply, tokens, _ = model.ask(f"{instructions}\n---\n\n{routing.navigator_task(skills)}\n\n---\n\n{given}",
                                         routing.navigator_form(skills))
            draft = json.loads(reply)
            right = draft["next"] == kind and re.search(pattern, draft["answer"], re.IGNORECASE) and \
                not CLAIMS.search(draft["answer"])
            failed += not right
            print(f"{'ok  ' if right else 'MISS'} {request}  ->  {draft['next']}: {' '.join(draft['answer'].split())[:400]}")
    print(f"{len(CASES) - failed} of {len(CASES)} replies were fine")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
