#!/usr/bin/env python3
"""Does the real Navigator remember an early part of a long chat? Usage: python3 practice/recall_test.py [--recent-only] [-v]

--recent-only shows how it does with just the last requests. Exit codes: 0 every answer was fine, 1 at least one was not.
"""
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import chat, routing  # noqa: E402
from mob.harness import approved, model, request, session  # noqa: E402

# A made-up chat: (what the user said, the short answer that was kept)
TALK = [
    ("hi, my NAS is called attic and it has four drives", "Nice to meet you. Attic sounds like a solid setup."),
    ("I want backups to run on Sunday night, because nobody uses it then", "Sunday night is a quiet time for backups."),
    ("how is my disk?", None),
    ("what is RAID?", "RAID combines several drives, so that one can fail without losing data."),
    ("suggest a name for my new camera server", "I suggest Lookout, because it watches over your home."),
    ("my budget for a new switch is 150 dollars", "That is enough for a good 8-port managed switch."),
    ("what is a VLAN?", "A VLAN splits one network into separate parts."),
    ("how do I boil an egg?", "About 7 minutes for a soft yolk, 10 for a hard one."),
    ("we decided to keep the cameras off the internet, right?", "Yes, keeping cameras off the internet is safer."),
    ("how is my memory?", None),
    ("my sister Dana needs a login for the photos", "You could give her an account that can only see photos."),
    ("what is Docker?", "Docker runs programs in separate containers."),
    ("I prefer Ansible over shell scripts", "Ansible is easier to repeat and review."),
    ("tell me a joke", "Why did the server go to the doctor? It had a bug."),
    ("what is DNS?", "DNS turns names into network addresses."),
    ("how long has my Mac been on?", None),
    ("what is a UPS?", "A UPS is a battery that keeps things running in a power cut."),
    ("how do I make good coffee?", "Use fresh beans and water just off the boil."),
]
UNKNOWN = r"(?:n't|not|no)\b.*\b(?:know|told|tell|mention|said|say|have|sure|information|record|see|find|specif)"

# (question, what the answer must have, or the helper it must go to)
CASES = [
    ("what is my NAS called?", "attic"),
    ("which day did I want the backups to run?", "sunday"),
    ("why did I pick that night for backups?", r"nobody|no one|quiet|not (?:being )?used|isn't used"),
    ("what name did you suggest for the camera server?", "lookout"),
    ("how much can I spend on the switch?", "150"),
    ("who needs a login for the photos?", "dana|sister"),
    ("what did we decide about the cameras?", "internet"),
    ("do I like shell scripts or something else for automation?", "ansible"),
    ("remind me, how many drives does attic have?", "four|4"),
    ("what was the first thing I told you?", "attic|nas"),
    # These must not be led astray by the old chat.
    ("what is my router called?", UNKNOWN),
    ("which day did I say the plumber is coming?", UNKNOWN),
    ("how is my disk?", "mac-checkup"),
    ("how much disk space do I have left for backups?", "mac-checkup"),
    ("what is a reverse proxy?", "server"),
    ("thanks, that helps", "welcome|glad|happy|problem|anytime"),
]


def long_chat(home):
    talk = session.Session(home, "long")
    talk.create()
    for said, answer in TALK:
        talk.add("you", said)
        talk.add("thread", "0001")
        talk.add("memory", f"Asked: {said} " + (f"Answer: {answer}" if answer else "Looked at: disk. Answer: Looks fine."))
    return talk


def main():
    skills, failed, tokens = approved.skills(), 0, 0
    with model.server(), tempfile.TemporaryDirectory() as home:
        talk = long_chat(Path(home))
        for question, right in CASES:
            note = talk.note("" if "--recent-only" in sys.argv else question)
            given = chat.given(f"{routing.BEFORE}\n{note}\n\n", question)
            text, tokens_in, tokens_out = model.ask(f"{request.role('navigator')}\n---\n\n{routing.navigator_task(skills)}\n\n---\n\n{given}",
                                                    routing.navigator_form(skills))
            plan = json.loads(text)
            chosen, _ = routing.settle(skills, plan, note, question)
            shown = plan["answer"].strip() or "I don't have an answer to that."     # what the chat shows then
            fine = chosen == right if right in skills else \
                chosen not in skills and bool(re.search(right, shown.replace("\u2019", "'"), re.IGNORECASE | re.DOTALL))
            failed, tokens = failed + (not fine), tokens + tokens_in + tokens_out
            if not fine or "-v" in sys.argv:
                print(f"{'ok  ' if fine else 'MISS'} {question}  [{chosen}] {shown[:200]}")
    print(f"{len(CASES) - failed} of {len(CASES)} were fine, about {tokens // len(CASES):,} tokens each")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
