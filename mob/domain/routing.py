"""Who takes a request: the Navigator itself, or one helper. The model suggests, and code settles it."""
import re

from . import chat
from .checks import numbers
from .forms import SHORT, form

WHY = re.compile(r"\s*(?:why|how come|what's making|what is making)\b", re.IGNORECASE)
NO_CAUSE = "I can't tell the cause yet, only how things are now."
WIDER = re.compile(r"\b(?:everything|all of|both|the first)\b", re.IGNORECASE)    # more than the last look
HELPER = re.compile(r"\bhelpers?\b|\bmyself\b|\bhand (?:you|it|this) over\b", re.IGNORECASE)
MOST_PARTS = 3      # helpers for one message; a bigger job needs a plan first
ITSELF = "answer"   # a part that the Navigator answers by itself
BEFORE = "The conversation so far:"


def with_choices(skills):
    """Skills with more than one check. For the others there is nothing to choose, so the model is not asked."""
    return [skill for skill in skills.values() if len(skill.CHECKS) > 1]


def topics(skills):
    return "; ".join(skill.TOPICS for skill in skills.values())


def navigator_form(skills):
    choices = [check for skill in with_choices(skills) for check in skill.CHECKS]
    checks = {"type": "array", "items": {"type": "string", "enum": choices}} if choices else \
        {"type": "array", "items": {"type": "string"}, "maxItems": 0}
    return form(
        meaning=SHORT,
        same={"type": "boolean"},
        next={"type": "string", "enum": ["answer", "cannot", *skills]},
        checks=checks,
        more={"type": "array", "maxItems": MOST_PARTS - 1, "items": form(
            meaning=SHORT, next={"type": "string", "enum": [ITSELF, *skills]}, checks=checks)},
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
- more: an empty list, unless the user asks for separate things and one of them needs a helper. Then one entry for each
  other thing, with "answer" for one you can answer yourself, and meaning is only about the first thing. Checks of the
  same helper are not separate things.
- cannot: only for a helper. If part of the request needs something no helper does, one short, friendly sentence
  telling the user which part you can't do yet. This includes changing things and explaining causes, such as why
  something is slow. Otherwise an empty string.
- answer: for a helper, an empty string. {chat.STYLE}"""


def chosen(skills, plan):
    """The checks to run for this plan, in the skill's own order. Empty if the Navigator replies itself."""
    skill = skills.get(plan["next"])
    if not skill:
        return []
    picked = {*plan["checks"], *(named(skill, plan["meaning"]) if plan["checks"] else ())}
    return [name for name in skill.CHECKS if name in picked or len(skill.CHECKS) == 1]


def named(skill, text):
    """The checks that the text names. The model sometimes writes the right question but picks too few checks."""
    words = set(re.findall(r"[a-z]+", text.lower()))
    return [check for check, names in getattr(skill, "NAMES", {}).items() if names & words]


def others(skills, plan):
    """The other parts of the message: (helper, checks, question). Code drops empty and double ones, and a part for the
    Navigator itself if its main answer is already its own."""
    found = []
    for item in plan["more"]:
        checks, question = chosen(skills, item), item["meaning"].strip()
        needed = checks or (item["next"] == ITSELF and plan["next"] in skills)
        if needed and question and (item["next"], checks) not in [(name, before) for name, before, _ in found]:
            found.append((item["next"], checks, question))
    return found


def joined(skills, parts):
    """Two parts for a helper that takes readings become one, so it looks only once."""
    found = []
    for name, checks, question in parts:
        same = next((index for index, part in enumerate(found) if part[0] == name and hasattr(skills.get(name), "look")), None)
        if same is None:
            found.append((name, checks, question))
        else:
            both = {*found[same][1], *checks}
            found[same] = (name, [check for check in skills[name].CHECKS if check in both], f"{found[same][2]} {question}")
    return found


def asking(skills, parts):
    """The line that says who is asked, and why. Code writes it, from words that each skill brings."""
    jobs = []
    for name, checks, _ in parts:
        if name == ITSELF:
            continue
        asks = skills[name].ASKS
        job = " and ".join(asks[check] for check in checks)
        jobs.append(f"{job}, because {skills[name].WHY}")
    return "Asking the Scout to " + "; and to ".join(jobs)


def last_looked(skills, note):
    """The skill and checks of the most recent request in the chat note. Nothing if it was a normal question."""
    recent = [line for line in note.split("\n") if line.startswith("- Most recent:")]
    found = re.search(r" Looked at: ([a-z, -]+)\. Answer:", recent[-1]) if recent else None
    checks = found.group(1).split(", ") if found else []
    for name, skill in skills.items():
        if checks and set(checks) <= set(skill.CHECKS):
            return name, checks
    return None, []


def settle(skills, plan, note, said=""):
    """Return (what is next, checks). The model suggests, and code corrects known mistakes:
    - "is that normal?": it picks everything, or answers from memory. Code uses what was looked at last.
    - It repeats an old reading from the chat. Readings change, so code looks again.
    - "why is my Mac slow?": it gives up without looking. Code shows how things are now."""
    checks = chosen(skills, plan)
    if plan["more"] and checks and len(checks) == len(skills[plan["next"]].CHECKS) and not WIDER.search(said):
        checks = named(skills[plan["next"]], said) or checks  # "What is RAID, and how is my memory?" needs one check.
    name, before = last_looked(skills, note)
    vague = not checks or (plan["next"] == name and len(checks) == len(skills[name].CHECKS))
    if plan["same"] and before and vague and not (checks and WIDER.search(said)) and plan["next"] != "cannot":
        return name, before
    if plan["next"] == "answer" and before and old_numbers(plan["answer"], note, said):
        return name, before
    if plan["next"] == "cannot" and WHY.match(said):
        for name, skill in skills.items():
            if any(words in said.lower() for words in getattr(skill, "ABOUT", ())):
                return name, list(skill.CHECKS)
            if named(skill, said):
                return name, named(skill, said)
    return plan["next"], checks


def old_numbers(answer, note, said):
    """Numbers in the answer that can only come from an earlier reading. Single digits are too common to count."""
    return {number for number in numbers(answer) & numbers(note.split("\n")[-1]) - numbers(said) if len(number) > 1}
