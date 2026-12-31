"""Moves a chat to a fresh session: saves a short handoff, then starts the new session from it."""
import json
import re
from datetime import datetime

from ..domain.forms import OutOfScope
from ..orchestration import handoff, loop
from . import approved, request
from . import session as sessions


def last_readings(session):
    """The newest reading of each check, read from the logs by code."""
    found = {}
    labels = {check: label for skill in approved.skills().values()
              for check, label in getattr(skill, "LABELS", {}).items()}
    for number in reversed(session.threads()):
        file = session.home / "threads" / number / "facts.json"
        try:
            facts = json.loads(file.read_text(encoding="utf-8"))
            when = datetime.fromtimestamp(file.stat().st_mtime).strftime("%b %d, %H:%M")
        except (OSError, ValueError):
            continue
        for name, fact in facts.items():
            if name in labels:
                found.setdefault(name, f"{labels[name]}: {fact['reading']} [{fact['status']}] ({when})")
    return [found[name] for name in labels if name in found]


def next_name(session):
    """rental becomes rental-2, then rental-3. A name like unit-4 that was never handed off becomes unit-4-2."""
    base, number = session.name, 1
    if session.handoff():
        match = re.fullmatch(r"(.+)-(\d+)", session.name)
        if match:
            base, number = match.group(1), int(match.group(2))
    while True:
        number += 1
        name = f"{base[:29 - len(str(number))].rstrip('-')}-{number}"
        if not sessions.Session(session.home, name).exists():
            return name


def save(session, plan):
    session.handoff_file.write_text(handoff.render(plan), encoding="utf-8")
    session.handoff_file.with_suffix(".json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")


def load(session):
    return json.loads(session.handoff_file.with_suffix(".json").read_text(encoding="utf-8"))


def write(session, given, show, why):
    """Have the Navigator write the draft, in a thread of its own. Returns None if it could not be trusted."""
    def job(mob):
        mob.thread.log("user", "asked", text=why)
        try:
            draft = handoff.summarize(mob, given)
        except (OutOfScope, loop.Stop) as exc:
            mob.thread.log("code", "blocked", reason=str(exc))
            draft = None
        mob.thread.log("code", "finished", result="handed off" if draft else "handed off, plain", calls=mob.calls,
                       tokens=mob.tokens)
        return draft
    return request.work(session.home, job, show, lambda number: None)[0]


def create(session, show):
    """Write the handoff and the new session's first lines. Returns the new session."""
    lines, readings, before = handoff.transcript(session), last_readings(session), session.handoff()
    given = (f"The handoff this session started from:\n{before}\n\n" if before else "") + \
        "The chat, oldest first:\n" + "\n".join(lines) + \
        "\n\nLast readings:\n" + "\n".join(readings or ["none"])
    draft = write(session, given, show, "Start a fresh session.")
    asked = [line[len("User: "):] for line in lines if line.startswith("User: ")]
    new = sessions.Session(session.home, next_name(session))
    plan = {"old": session.name, "new": new.name, "draft": draft, "asked": asked[-10:], "readings": readings,
            "corrections": []}
    new.create()
    save(new, plan)
    if session.draft():     # The last draft moves along, so it can still be changed and saved.
        new.add("draft", json.dumps(session.draft(), ensure_ascii=False))
    for line in session.memories():
        new.add("memory", line)
    new.add("mob", handoff.game_plan(plan))
    new.add("plan", "check")
    return new


def correct(session, correction, show):
    """Change the plan the way the user asked. Returns the new game plan."""
    plan = load(session)
    given = f"The current handoff:\n{handoff.render(plan)}\nThe user says this is wrong or out of date:\n{correction}\n\n" \
        "Write the whole handoff again with that fixed. Remove anything the user says no longer applies, and keep the rest."
    draft = write(session, given, show, f"Change the plan: {correction}")
    # Saved word for word, so it counts even if the model missed the point.
    plan["corrections"].append(correction)
    plan["draft"] = draft or plan["draft"]
    save(session, plan)
    return handoff.game_plan(plan) if draft else "I saved your correction, but couldn't rewrite the plan.\n" + handoff.game_plan(plan)
