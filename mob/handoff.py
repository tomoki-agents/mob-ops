"""Moves a chat to a fresh session: writes a short handoff, then starts the new session from it."""
import json
import re
from datetime import datetime

from . import checkup, loop, request, session as sessions

MOST = 30       # requests given to the model; older ones are in the previous handoff
ITEMS = {"type": "array", "items": loop.SHORT, "maxItems": 5}
FORM = loop.form(doing=loop.SHORT, wants=ITEMS, known=ITEMS, open=ITEMS, next=loop.SHORT)
TASK = """Your task: write a handoff, so a new session can carry on without reading this chat.

Rules:
- Use only what is below. Copy numbers exactly. Do not guess or add advice.
- Keep anything the user would have to repeat if it were lost.
- Leave out small talk and repeated checks.

Form:
- doing: one sentence on what the user is trying to get done.
- wants: plans, worries, limits, and preferences the user told us, close to their own words.
- known: what we found out, most important first.
- open: questions the user asked that were not fully answered, and things we could not do.
- next: always one full sentence. The most useful next step, using only checks of disk, memory, or uptime.
If there is nothing to say for wants, known, or open, leave that list empty."""


def transcript(session):
    """The user's requests and what came of them. Replies to offers are not requests, so they are left out."""
    lines, said = [], ""
    for entry in session.history():
        if entry["who"] == "you":
            said = entry["text"][:500]
        elif entry["who"] == "thread":
            lines.append(f"User: {said}")
        elif entry["who"] == "memory":
            lines.append(f"Result: {entry['text']}")
    return lines[-2 * MOST:]


def last_readings(session):
    """The newest reading of each check, read from the logs by code."""
    found = {}
    for number in reversed(session.threads()):
        file = session.home / "threads" / number / "facts.json"
        try:
            facts = json.loads(file.read_text(encoding="utf-8"))
            when = datetime.fromtimestamp(file.stat().st_mtime).strftime("%b %d, %H:%M")
        except (OSError, ValueError):
            continue
        for name, fact in facts.items():
            found.setdefault(name, f"{loop.LABELS[name]}: {fact['reading']} [{fact['status']}] ({when})")
    return [found[name] for name in checkup.CHECKS if name in found]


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


def summarize(mob, given):
    """Ask the Navigator for the handoff. Returns None if two tries could not be trusted."""
    allowed = loop.numbers(given)  # Taken now, because a refusal below repeats the invented numbers.
    for _ in (1, 2):
        draft, _ = mob.ask("navigator", TASK, given, FORM)
        words = " ".join([draft["doing"], draft["next"], *draft["wants"], *draft["known"], *draft["open"]])
        invented = sorted(loop.numbers(words) - allowed)
        if not invented:
            if not re.search(r"[a-z]{2}", draft["next"].lower()):
                draft["next"] = "Nothing planned. Tell me what you'd like to look at."
            return draft
        mob.thread.log("code", "draft refused", problems=invented)
        given += f"\n\nYour draft was refused. These numbers are not in the chat: {', '.join(invented)}"
    return None


def section(title, lines, empty="Nothing."):
    return "\n".join([f"**{title}**"] + [f"- {line}" for line in lines or [empty]])


def render(old, new, draft, asked, readings):
    parts = [f"# Handoff: {old} to {new}"]
    if draft:
        parts += [f"**What we're doing:** {draft['doing']}", section("What you told me", draft["wants"]),
                  section("What we know", draft["known"])]
    else:
        parts += ["I couldn't write a summary I trust, so here is what you asked.", section("You asked", asked)]
    parts.append(section("Last readings", readings, "None yet."))
    if draft:
        parts += [section("Still open", draft["open"]), f"**Next step:** {draft['next']}"]
    return "\n\n".join(parts + [f"The full chat is saved in the session \"{old}\"."]) + "\n"


def create(session, show):
    """Write the handoff and the new session's first lines. Returns the new session."""
    lines, readings, before = transcript(session), last_readings(session), session.handoff()
    given = (f"The handoff this session started from:\n{before}\n\n" if before else "") + \
        "The chat, oldest first:\n" + "\n".join(lines) + \
        "\n\nLast readings:\n" + "\n".join(readings or ["none"])

    def job(mob):
        mob.thread.log("user", "asked", text="Start a fresh session.")
        try:
            draft = summarize(mob, given)
        except (loop.OutOfScope, loop.Stop) as exc:
            mob.thread.log("code", "blocked", reason=str(exc))
            draft = None
        mob.thread.log("code", "finished", result="handed off" if draft else "handed off, plain", calls=mob.calls,
                       tokens=mob.tokens)
        return draft
    draft, _ = request.work(session.home, job, show, lambda number: None)

    new = sessions.Session(session.home, next_name(session))
    asked = [line[len("User: "):] for line in lines if line.startswith("User: ")]
    text = render(session.name, new.name, draft, asked[-10:], readings)
    new.create()
    new.handoff_file.write_text(text, encoding="utf-8")
    for line in session.memories():
        new.add("memory", line)
    new.add("mob", f"Fresh start. Here is what I carried over from \"{session.name}\":\n\n"
            + text.split("\n", 2)[2].strip().replace("**", ""))
    return new
