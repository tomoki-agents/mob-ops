"""Who takes a request: the Navigator itself, or one helper. The model suggests, and code settles it."""
import re

from . import chat
from .forms import SHORT, form

BEFORE = "The conversation so far:"


def with_choices(skills):
    """Skills with more than one check. For the others there is nothing to choose, so the model is not asked."""
    return [skill for skill in skills.values() if len(skill.CHECKS) > 1]


def topics(skills):
    return "; ".join(skill.TOPICS for skill in skills.values())


def navigator_form(skills):
    choices = [check for skill in with_choices(skills) for check in skill.CHECKS]
    return form(
        meaning=SHORT,
        same={"type": "boolean"},
        next={"type": "string", "enum": ["answer", "cannot", *skills]},
        checks={"type": "array", "items": {"type": "string", "enum": choices}} if choices else
        {"type": "array", "items": {"type": "string"}, "maxItems": 0},
        cannot=SHORT,
        answer=chat.ANSWER)


def navigator_task(skills):
    helpers = "\n".join(f"- {name}: {skill.MENU}" for name, skill in skills.items())
    hints = " ".join(skill.HINT for skill in with_choices(skills))
    return f"""Your task: reply to the user's request yourself, or hand it to one helper.

Reply yourself to normal conversation: general knowledge, explanations, ideas, advice, writing, code, small talk, and
what you can do. You run on the user's Mac, without the internet.

Hand over only when the request is about {topics(skills)}. You do not know those facts yourself, so never
answer them from memory or from the conversation. A follow-up about an earlier reading, such as whether it is good or
enough, also needs a fresh look, so hand it over again. The helpers:
{helpers}

The conversation so far, if there is one, only helps you understand short follow-ups such as "and the
memory?". Act on the user's request now, not on earlier ones.

{chat.offers(skills)}

Form:
- meaning: the request as one full question that makes sense without the conversation. Add nothing else.
- same: true if the request is about the most recent reading and names nothing else, such as "check that again" or
  "is that good?". false if it names what it wants, is about something new, or there was no reading.
- next: "answer" to reply yourself. A helper's name to hand over. "cannot" if it needs live information, such as
  weather, news, or prices, or needs something to be done or looked at that no helper does.
- checks: only for a helper, only the checks the request needs. {hints}
  Words like "that", "it", or "again" mean only what the most recent request looked at. Otherwise an empty list.
- cannot: only for a helper. If part of the request needs more than its readings, one short, friendly sentence
  telling the user which part you can't do yet. This includes changing things and explaining causes, such as why
  something is slow. Otherwise an empty string.
- answer: for a helper, an empty string. {chat.STYLE}"""


def chosen(skills, plan):
    """The checks to run for this plan, in the skill's own order. Empty if the Navigator replies itself."""
    skill = skills.get(plan["next"])
    if not skill:
        return []
    return [name for name in skill.CHECKS if name in plan["checks"] or len(skill.CHECKS) == 1]


def last_looked(skills, note):
    """The skill and checks of the most recent request in the chat note. Nothing if it was a normal question."""
    recent = [line for line in note.split("\n") if line.startswith("- Most recent:")]
    found = re.search(r" Looked at: ([a-z, -]+)\. Answer:", recent[-1]) if recent else None
    checks = found.group(1).split(", ") if found else []
    for name, skill in skills.items():
        if checks and set(checks) <= set(skill.CHECKS):
            return name, checks
    return None, []


def settle(skills, plan, note):
    """Return (what is next, checks). For "is that normal?" the model often picks everything, or answers from memory.
    Then code uses what was looked at last. A specific choice by the model always stands."""
    checks = chosen(skills, plan)
    name, before = last_looked(skills, note)
    vague = not checks or (plan["next"] == name and len(checks) == len(skills[name].CHECKS))
    if plan["same"] and before and vague and plan["next"] != "cannot":
        return name, before
    return plan["next"], checks
