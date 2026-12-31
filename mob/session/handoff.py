"""Moves a chat to a fresh session: writes a short handoff, then starts the new session from it."""
import json
import re
from datetime import datetime

from ..engine import approved, loop, request
from . import session as sessions

NOTHING = "Nothing planned. Tell me what you'd like to look at."
MOST = 30       # requests given to the model; older ones are in the previous handoff
ITEMS = {"type": "array", "items": loop.SHORT, "maxItems": 5}
FORM = loop.form(doing=loop.SHORT, wants=ITEMS, known=ITEMS, open=ITEMS, next=loop.SHORT)


def task(skills):
    return f"""Your task: write a handoff, so a new session can carry on without reading this chat.

Rules:
- Use only what is below. Copy numbers exactly. Do not guess or add advice.
- Keep anything the user would have to repeat if it were lost: goals, decisions, days and dates, and open questions.
- Leave out small talk and repeated checks.

Form:
- doing: one sentence on what the user is trying to get done.
- wants: plans, worries, limits, and preferences the user told us, close to their own words. Never questions.
- known: what we found out, most important first.
- open: questions the user asked that were not fully answered, and things we could not do.
- next: always one full sentence. The most useful next step, using only checks of {loop.topics(skills)}.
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


def summarize(mob, given):
    """Ask the Navigator for the handoff. Returns None if two tries could not be trusted."""
    allowed = loop.numbers(given)  # Taken now, because a refusal below repeats the invented numbers.
    for _ in (1, 2):
        draft, _ = mob.ask("navigator", task(mob.skills), given, FORM)
        words = " ".join([draft["doing"], draft["next"], *draft["wants"], *draft["known"], *draft["open"]])
        invented = sorted(loop.numbers(words) - allowed)
        if not invented:
            if not re.search(r"[a-z]{2}", draft["next"].lower()):
                draft["next"] = NOTHING
            return draft
        mob.thread.log("code", "draft refused", problems=invented)
        given += f"\n\nYour draft was refused. These numbers are not in the chat: {', '.join(invented)}"
    return None


def section(title, lines, empty="Nothing."):
    return "\n".join([f"**{title}**"] + [f"- {line}" for line in lines or [empty]])


def render(plan):
    draft = plan["draft"]
    parts = [f"# Handoff: {plan['old']} to {plan['new']}"]
    if draft:
        parts += [f"**What we're doing:** {draft['doing']}", section("What you told me", draft["wants"])]
    else:
        parts += ["I couldn't write a summary I trust, so here is what you asked.", section("You asked", plan["asked"])]
    if plan["corrections"]:
        parts.append(section("Your corrections, which win over anything else here", plan["corrections"]))
    if draft:
        parts.append(section("What we know", draft["known"]))
    parts.append(section("Last readings", plan["readings"], "None yet."))
    if draft:
        parts += [section("Still open", draft["open"]), f"**Next step:** {draft['next']}"]
    return "\n\n".join(parts + [f"The full chat is saved in the session \"{plan['old']}\"."]) + "\n"


def save(session, plan):
    session.handoff_file.write_text(render(plan), encoding="utf-8")
    session.handoff_file.with_suffix(".json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")


def load(session):
    return json.loads(session.handoff_file.with_suffix(".json").read_text(encoding="utf-8"))


def game_plan(plan):
    """The handoff in a few lines. Plain code, because the thinking is already done."""
    draft = plan["draft"]
    if draft:
        lines = [f"- Goal: {draft['doing']}"]
        lines += [f"- Keep in mind: {'; '.join(draft['wants'][:3])}"] if draft["wants"] else []
        lines += [f"- Still open: {draft['open'][0]}"] if draft["open"] else []
        lines += [f"- Next: {draft['next']}"]
    else:
        lines = [f"- You asked: {text}" for text in plan["asked"][-3:]]
    return "Here's the plan:\n" + "\n".join(lines) + "\nIs this right? Say go to start, or re-plan to change it."


def write(session, given, show, why):
    """Have the Navigator write the draft, in a thread of its own. Returns None if it could not be trusted."""
    def job(mob):
        mob.thread.log("user", "asked", text=why)
        try:
            draft = summarize(mob, given)
        except (loop.OutOfScope, loop.Stop) as exc:
            mob.thread.log("code", "blocked", reason=str(exc))
            draft = None
        mob.thread.log("code", "finished", result="handed off" if draft else "handed off, plain", calls=mob.calls,
                       tokens=mob.tokens)
        return draft
    return request.work(session.home, job, show, lambda number: None)[0]


def create(session, show):
    """Write the handoff and the new session's first lines. Returns the new session."""
    lines, readings, before = transcript(session), last_readings(session), session.handoff()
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
    for line in session.memories():
        new.add("memory", line)
    new.add("mob", game_plan(plan))
    new.add("plan", "check")
    return new


def correct(session, correction, show):
    """Change the plan the way the user asked. Returns the new game plan."""
    plan = load(session)
    given = f"The current handoff:\n{render(plan)}\nThe user says this is wrong or out of date:\n{correction}\n\n" \
        "Write the whole handoff again with that fixed. Remove anything the user says no longer applies, and keep the rest."
    draft = write(session, given, show, f"Change the plan: {correction}")
    # Saved word for word, so it counts even if the model missed the point.
    plan["corrections"].append(correction)
    plan["draft"] = draft or plan["draft"]
    save(session, plan)
    return game_plan(plan) if draft else "I saved your correction, but couldn't rewrite the plan.\n" + game_plan(plan)
