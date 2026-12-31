"""What goes into a handoff to a fresh session, and how the plan is said back. It opens no files."""
import re

from ..domain.checks import numbers
from ..domain.forms import SHORT, form
from ..domain.routing import topics

NOTHING = "Nothing planned. Tell me what you'd like to look at."
MOST = 30       # requests given to the model; older ones are in the previous handoff
ROOM = 16000    # and at most this many characters of them, so the model sees all of it
ITEMS = {"type": "array", "items": SHORT, "maxItems": 5}
FORM = form(doing=SHORT, wants=ITEMS, known=ITEMS, open=ITEMS, next=SHORT)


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
- next: always one full sentence. The most useful next step, using only checks of {topics(skills)}.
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
    lines = lines[-2 * MOST:]
    while len(lines) > 2 and size(lines) > ROOM:
        lines = lines[1:]
    return lines


def size(lines):
    return sum(len(line) for line in lines)


def summarize(mob, given):
    """Ask the Navigator for the handoff. Returns None if two tries could not be trusted."""
    allowed = numbers(given)  # Taken now, because a refusal below repeats the invented numbers.
    for _ in (1, 2):
        draft, _ = mob.ask("navigator", task(mob.skills), given, FORM)
        words = " ".join([draft["doing"], draft["next"], *draft["wants"], *draft["known"], *draft["open"]])
        invented = sorted(numbers(words) - allowed)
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
