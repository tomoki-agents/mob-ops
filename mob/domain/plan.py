"""The game plan for a big job: its form, the checks on it, and how it looks in the chat. Code sets the shape, so a plan
always has at most 5 slices, and a draft is never the last word: the Critic comes after it."""
import re

from .checks import claims_an_action
from .forms import SHORT, form
from .size import CHANGES, TELLING, WISH, WRITING, size

MOST = 5
SCOUT, DRIVER, CRITIC = "Scout", "Driver", "Critic"
NO_TOOL = "none"
TEXT_ONLY = re.compile(rf"\s*(?:{WRITING}|{TELLING}|outline|list)\b", re.IGNORECASE)   # "Draft the restart steps" changes nothing.
FIXES = re.compile(r"\b(?:feedback|critic(?:'s)?|corrections)\b", re.IGNORECASE)
REVIEW = {"tool": NO_TOOL, "ask": "", "does": "Check that the draft is right, safe, and clear", "owner": CRITIC, "done": "No mistakes are left, or you know about them"}



def plan_form(skills):
    return form(goal=SHORT, slices={"type": "array", "maxItems": MOST, "items": form(
        owner={"type": "string", "enum": [SCOUT, DRIVER, CRITIC]}, tool={"type": "string", "enum": [NO_TOOL, *skills]},
        ask=SHORT, does=SHORT, done=SHORT)})


def task(skills):
    tools = "\n".join(f"  - {name}: {skill.TOPICS}" for name, skill in skills.items())
    return f"""Your task: write a game plan for a big job, in small slices. The user agrees to it before any work starts.

Who can own a slice:
- Scout: looks something up with one of its tools, and nothing else. Leave the Scout out if no tool helps:
{tools}
- Driver: writes the text. It already has general knowledge, so nobody needs to research that first.
- Critic: checks a draft for mistakes, risks, and unclear parts. Comes after the Driver. What it finds is fixed in the
  same slice, so never plan a slice for feedback.

Rules:
- As few slices as the job needs, at most 5. Each one is useful by itself.
- Use only what the user said. Do not make up facts, numbers, or names about their setup.
- Do not do the job here. Only plan it.

Form:
- goal: what the user gets in the end, in one short sentence.
- slices: in order. For each one:
  - tool: for the Scout, the tool it uses. "none" for the Driver and the Critic.
  - ask: for the Scout, one short question for its tool, such as "which files mention backups?" or "how much disk space is
    left?". Only the words that matter. Otherwise an empty string.
  - does: what happens, as a short order that starts with a verb and makes sense by itself.
  - owner: Scout, Driver, or Critic.
  - done: how the user can tell that the slice is finished, in a few words."""


def simple(request, skills):
    """The plan code falls back to when the model's plan can't be used."""
    finder = next((name for name, skill in skills.items() if hasattr(skill, "search")), NO_TOOL)
    look = {"owner": SCOUT, "tool": finder, "ask": f"which files mention {request}"[:200], "does": f"Find files about: {request}"[:200], "done": "You know what is already there"}
    write = {"owner": DRIVER, "tool": NO_TOOL, "ask": "", "does": f"Write a draft: {request}"[:200], "done": "You can read the draft here"}
    return {"goal": request[:200], "slices": tidy([look, write])}


def tidy(slices, before=()):
    """Drop a look without a tool, a review with nothing to review, and a slice that only repeats the Critic's fixes, and add one after the last draft. `before` are slices already done."""
    found = []
    for item in slices:
        drafted = any(one["owner"] == DRIVER for one in [*before, *found])
        useful = {SCOUT: item["tool"] != NO_TOOL, CRITIC: drafted,
                  DRIVER: not (drafted and FIXES.search(item["does"]))}[item["owner"]]
        if item["does"].strip() and useful:
            found.append(item)
    owners = [one["owner"] for one in found]
    if DRIVER in owners and CRITIC not in owners[len(owners) - owners[::-1].index(DRIVER):]:
        found.append(REVIEW)
    return found


def check(plan, known, before=()):
    """Checks that need no judgment. `known` is everything the model was shown."""
    text = " ".join([plan["goal"]] + [f"{one['does']} {one['done']}" for one in plan["slices"]])
    problems = []
    if not plan["goal"].strip() or not plan["slices"]:
        problems.append("write a goal and at least one slice")
    if len(before) + len(plan["slices"]) > MOST:
        problems.append(f"use at most {MOST - len(before)} slices, with a Critic slice after the last Driver slice")
    invented = set(re.findall(r"\d+", text)) - set(re.findall(r"\d+", known))
    if invented:
        problems.append(f"leave out these numbers, the user did not give them: {', '.join(sorted(invented))}")
    if claims_an_action(text):
        problems.append("nothing was done yet, so do not say that it was")
    return problems


def changes(item):
    """True if this slice would change something for real. Code reads its words, whoever owns it."""
    return not TEXT_ONLY.match(item["does"]) and CHANGES in size(item["does"]).reasons


def show(job):
    """The plan in the chat. Slices that are done are ticked."""
    lines = [f"Goal: {job['goal']}", ""]
    for number, item in enumerate(job["slices"], 1):
        mark = "done" if number <= job["step"] else item["owner"]
        lines += [f"Slice {number}  {item['does']}  ({mark})", f"         Done when: {item['done']}"]
    if job["change"]:
        return "\n".join(lines + ["", "I can't change anything yet, so this only gets you a written plan for it."])
    blocked = [str(number) for number, item in enumerate(job["slices"], 1) if number > job["step"] and changes(item)]
    if blocked:
        lines += ["", f"Slice {' and '.join(blocked)} would change something. I can't do that yet, so I'll stop there."]
    return "\n".join(lines)


def why(found):
    if found.reasons == [WISH]:
        return "Here's a plan first, as you asked."
    *most, last = found.reasons
    return f"This is a big job: {', '.join(most) + ', and ' if most else ''}{last}. So here's a plan first."


def short(job):
    """For the chat note. Only the plan itself, never what a slice found in a file."""
    steps = "; ".join(f"{number} {item['does']}" for number, item in enumerate(job["slices"], 1))
    return f"Asked: {job['request'][:200]} Answer: Game plan, {job['step']} of {len(job['slices'])} slices done: {steps}"


# What the user can say while a plan is open.
GO = {"go", "yes", "y", "go ahead", "next", "ok", "okay", "ok go", "yes go"}
STOP = {"stop", "cancel", "never mind", "nevermind", "forget it", "drop it", "stop the plan", "cancel the plan"}
CHANGE = re.compile(r"(?:re-?plan|change(?: the plan)?|no)\b[\s,.:!-]*(.*)", re.IGNORECASE | re.DOTALL)
ASIDE = re.compile(r"(?:how|what|what's|why|which|who|where|when|should|is|are|am|do|does|did|was|can|could|explain|tell me|"
                   r"thanks|thank you|hi|hello|hey|great|cool|nice)\b", re.IGNORECASE)


def meant(reply, fresh):
    """What a reply means: (go, stop, change, or aside; the change). `fresh` is True right after the plan was shown."""
    plain = reply.lower().strip(".! ")
    if plain in GO:
        return "go", ""
    if plain in STOP:
        return "stop", ""
    change = CHANGE.fullmatch(reply.strip())
    if change:
        return "change", change.group(1).strip()
    aside = not fresh or ASIDE.match(reply.strip()) or reply.strip().endswith("?")
    return ("aside", "") if aside else ("change", reply.strip())
