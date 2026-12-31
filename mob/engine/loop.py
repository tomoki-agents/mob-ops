"""Runs one request. Plain code decides the order; the model only makes judgment calls."""
import hashlib
import json
import re
import time
from pathlib import Path

from . import approved, chat, pages

ROOT = Path(__file__).resolve().parent.parent.parent
BUDGET = 6          # model calls per request
SHORT = {"type": "string", "maxLength": 200}


def form(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def with_choices(skills):
    """Skills with more than one check. For the others there is nothing to choose, so the model is not asked."""
    return [skill for skill in skills.values() if len(skill.CHECKS) > 1]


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


def scout_form(skill):
    return form(
        headline=SHORT,
        lines={"type": "array", "items": form(
            check={"type": "string", "enum": list(skill.CHECKS)}, text=SHORT)},
        missing=SHORT)


CRITIC_FORM = form(
    verdicts={"type": "array", "items": form(
        line={"type": "integer"}, supported={"type": "boolean"}, reason=SHORT)})

BEFORE = "The conversation so far:"


def topics(skills):
    return "; ".join(skill.TOPICS for skill in skills.values())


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


def scout_task(skill):
    return f"""Your task: explain these readings to the user in plain words.

Rules:
- Use only the readings below. Copy numbers exactly as written. Add no other numbers.
- status is already decided: ok, watch, problem, or unknown. Your words must match it.
- Do not give causes, advice, or predictions.

Form:
- headline: one short sentence that answers the user's question.
- lines: for each reading, one full sentence that names what it is about, such as {skill.SUBJECTS}.
- missing: anything you needed but were not given. Otherwise an empty string."""


def critic_task(skill):
    return f"""Your task: compare a draft with the readings. You did not write the draft. Look for mistakes.
The readings come from {skill.SOURCE}. Judge each line on its own, even if another line is wrong.

For every numbered line, decide:
- supported: true only if the readings back up everything the line says.
- reason: if not supported, what is wrong, in a few words. Otherwise an empty string.
A line is not supported if it has a wrong number, a cause, advice, or a mood that does not match the status."""


class OutOfScope(Exception):
    """An agent's answer did not fit its form. It is blocked, not retried."""


class Stop(Exception):
    """The loop stopped itself. The message is shown to the user."""


def fit(value, shape, where="answer"):
    """Check an answer against its form. The model server enforces it too; this does not rely on that."""
    kind = shape["type"]
    right = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}[kind]
    if type(value) is not right:
        raise OutOfScope(f"{where} is not {kind}")
    if "enum" in shape and value not in shape["enum"]:
        raise OutOfScope(f"{where} is not an allowed choice")
    if kind == "string" and len(value) > shape.get("maxLength", len(value)):
        raise OutOfScope(f"{where} is too long")
    if kind == "array":
        if len(value) > shape.get("maxItems", len(value)):
            raise OutOfScope(f"{where} has too many items")
        for item in value:
            fit(item, shape["items"], where)
    if kind == "object":
        if set(value) != set(shape["properties"]):
            raise OutOfScope(f"{where} has missing or extra fields")
        for name, item in value.items():
            fit(item, shape["properties"][name], name)


class Mob:
    def __init__(self, thread, reports, ask, show=lambda who, text: None, skills=None):
        self.thread, self.reports, self.model, self.show = thread, reports, ask, show
        self.skills = skills or approved.skills()
        self.calls, self.tokens, self.seen = 0, 0, set()
        self.memory = None      # one line about this request, for the chat note

    def ask(self, role, task, given, shape):
        """Call one worker with a fresh context: its role, its task, and only what it needs."""
        instructions = (ROOT / "roles" / f"{role}.md").read_text(encoding="utf-8")
        prompt = f"{instructions}\n---\n\n{task}\n\n---\n\n{given}"
        key = hashlib.sha256(prompt.encode()).hexdigest()
        if key in self.seen:
            raise Stop("I was about to ask the same thing twice, so I stopped.")
        if self.calls >= BUDGET:
            raise Stop("This took more steps than it should, so I stopped.")
        self.seen.add(key)
        self.calls += 1
        self.thread.log(role, "started")
        started = time.time()
        text, tokens_in, tokens_out = self.model(prompt, shape)
        seconds = round(time.time() - started, 2)
        self.tokens += tokens_in + tokens_out
        self.thread.log(role, "model call", prompt=prompt, output=text, tokens_in=tokens_in,
                        tokens_out=tokens_out, seconds=seconds, handed_over=len(given),
                        instructions=hashlib.sha256((instructions + task).encode()).hexdigest()[:12])
        try:
            answer = json.loads(text)
        except ValueError:
            raise OutOfScope(f"the {role}'s answer was not a form") from None
        fit(answer, shape)
        return answer, seconds

    def run(self, request, note=""):
        """Return the message for the user. The note says what the chat was about so far."""
        started = time.time()
        self.thread.log("user", "asked", text=request)
        early = {name: skill.look() for name, skill in self.skills.items() if skill.LOOK_FIRST}
        try:
            message, result = self.steps(request, early, note)
        except OutOfScope as exc:
            self.thread.log("code", "blocked", reason=str(exc))
            self.show("BLOCKED", str(exc))
            message, result = "One of my agents stepped outside its job, so I stopped. Nothing was changed.", "blocked"
        except Stop as exc:
            message, result = f"{exc} Nothing was changed.", "stopped"
        self.thread.log("code", "finished", result=result, calls=self.calls, tokens=self.tokens,
                        seconds=round(time.time() - started, 2), message=message)
        return message

    def steps(self, request, early, note):
        asked = f"{note}\n{request}"
        given = chat.given(f"{BEFORE}\n{note}\n\n" if note else "", request)
        plan, seconds = self.ask("navigator", navigator_task(self.skills), given, navigator_form(self.skills))
        if note:
            # Workers never see the chat, so they need the request spelled out.
            request = plan["meaning"] or request
        recipe, checks = settle(self.skills, plan, note)
        skill = self.skills.get(recipe)
        if recipe not in self.skills:
            return self.reply(request, recipe, plan["answer"], seconds)
        if not checks:  # It picked a helper but nothing for it to look at.
            return self.answer_after_all(request, given)
        self.show("NAVIGATOR", f"{skill.TITLE}: {', '.join(checks)}  ({seconds}s)")

        plan_line = f"Recipe: {skill.TITLE} ({', '.join(checks)})."
        self.thread.note(request, [plan_line], "Scout explains it.")
        if hasattr(skill, "read"):
            found = self.explain_page(skill, recipe, checks[0], request)
            if not found:
                self.show("CODE", "that page doesn't cover it, so this is a normal question")
                return self.answer_after_all(request, given)
            lines, decision, result, extra = found
        else:
            everything = early[recipe] if recipe in early else skill.look()
            facts = {name: everything[name] for name in checks}
            self.thread.save_facts(facts)
            self.thread.log("scout", "tool", tool=f"{recipe}.look", facts=facts)
            lines, decision, result, extra = self.explain_readings(skill, request, facts)

        text = "\n".join(lines)
        self.memory = f"Asked: {request} Looked at: {', '.join(checks)}. Answer: {lines[0]}"
        cannot = honest(chat.clean(plan["cannot"]), f"{asked}\n{text}")
        if cannot:
            self.memory += f" Could not do: {cannot}"
            text += f"\n\n{cannot}"
        report = self.save_report(request, text, extra)
        self.thread.note(request, [plan_line, decision, f"Report: {report}"], "Done.")
        if "```mermaid" in extra:
            text += f"\n\nThere's a diagram of this in report {self.thread.id}."
        return text, result

    def answer_after_all(self, request, given):
        """A helper had nothing for this request, so the Navigator is asked again, now without helpers."""
        draft, seconds = self.ask("navigator", chat.task(self.skills), given, chat.FORM)
        return self.reply(request, draft["next"], draft["answer"], seconds)

    def reply(self, request, kind, answer, seconds):
        """The Navigator's own words, from what the model knows. Code marks an answer as not checked."""
        answer = chat.clean(answer) or "I don't have an answer to that."
        if chat.claims_an_action(answer):
            self.thread.log("code", "false claim", text=answer)
            self.show("CODE", "it said it did something, which it can't")
            answer += f"\n\n{chat.NOTHING_DONE}"
        self.memory = f"Asked: {request} Answer: {chat.short(answer)}"
        self.thread.note(request, ["The Navigator replied by itself."], "Nothing. Waiting for the user.")
        if kind == "cannot":
            self.show("NAVIGATOR", f"can't do this one  ({seconds}s)")
            return answer, "no recipe"
        self.show("NAVIGATOR", f"answered from memory  ({seconds}s)")
        return f"{answer}\n\n{chat.NOT_CHECKED}", "answered"

    def explain_readings(self, skill, request, facts):
        """Return (lines for the user, what was decided, result, the end of the report)."""
        readings = "\n".join(f"- {name}: {fact['reading']} [status: {fact['status']}]" for name, fact in facts.items())
        source = f"Readings:\n{readings}"
        extra = "## Readings\n\n" + "\n".join(f"- {name}: {fact['reading']} ({fact['status']})"
                                              for name, fact in facts.items())
        draft = self.trusted_draft(
            request, source, scout_task(skill), scout_form(skill), critic_task(skill),
            check=lambda draft: check_draft(draft, facts, skill.WORDS),
            texts=lambda draft: [draft["headline"]] + [line["text"] for line in draft["lines"]])
        if draft:
            return [draft["headline"], ""] + \
                [f"- {skill.LABELS[line['check']]}: {line['text']}" for line in draft["lines"]], \
                "The Critic and the number check agree with the summary.", "checked", extra
        self.show("CODE", "giving you the plain numbers instead")
        return ["I couldn't write a summary I trust, so here are the numbers.", ""] + \
            [f"- {skill.LABELS[name]}: {fact['reading']}" for name, fact in facts.items()], \
            "Two drafts were refused, so the user got plain numbers.", "numbers only", extra

    def explain_page(self, skill, recipe, name, request):
        """The same, for a skill that opens a page instead of taking readings. It may bring its own writer.
        Returns None if the page does not cover the request."""
        writer = getattr(skill, "WRITER", pages)
        try:
            page = skill.read(name)
        except (OSError, ValueError) as exc:
            raise Stop(f"I couldn't read that: {exc}.") from exc
        self.thread.log("scout", "tool", tool=f"{recipe}.read", page=name)
        draft = self.trusted_draft(request, f"{writer.LABEL}:\n{page}", writer.SCOUT_TASK, writer.FORM, writer.CRITIC_TASK,
                                   check=lambda draft: writer.check(draft, page), texts=writer.for_critic)
        source = f"Source: {name}"
        if draft and not writer.covers(draft):
            return None
        if draft:
            return writer.show(draft, page), "The Critic and the code checks agree with the draft.", "checked", \
                f"{writer.extra(draft)}\n\n{source}".strip()
        self.show("CODE", "giving you a plain outline instead")
        return ["I couldn't write a version I trust, so here is a plain outline.", ""] + writer.outline(page), \
            "Two drafts were refused, so the user got an outline.", "outline only", source

    def trusted_draft(self, request, source, task, shape, critic, check, texts):
        """Have the Scout write, then code and the Critic check. Returns None if two drafts were refused."""
        given = f"The user's request:\n{request}\n\n{source}"
        for attempt in (1, 2):
            draft, seconds = self.ask("scout", task, given, shape)
            self.show("SCOUT", f"wrote a draft  ({seconds}s)")
            if draft.get("covered") is False:
                return draft  # There is nothing to check: the page is not about this.
            problems = check(draft)
            if problems:
                self.show("CODE", "found a mistake: " + "; ".join(problems))
            else:
                problems = self.review(critic, source, texts(draft))
            if not problems:
                return draft
            self.thread.log("code", "draft refused", attempt=attempt, problems=problems)
            # A retry must bring something new: the reasons.
            given += f"\n\nYour draft {attempt} was refused:\n" + json.dumps(draft) + "\nFix this:\n" + \
                "\n".join(f"- {problem}" for problem in problems)
        return None

    def review(self, task, source, texts):
        numbered = "\n".join(f"{number}. {text}" for number, text in enumerate(texts, 1))
        answer, seconds = self.ask("critic", task, f"{source}\n\nDraft:\n{numbered}", CRITIC_FORM)
        verdicts = answer["verdicts"]
        if sorted(verdict["line"] for verdict in verdicts) != list(range(1, len(texts) + 1)):
            self.show("CRITIC", f"skipped a line  ({seconds}s)")
            return ["The Critic did not check every line."]
        problems = [f"line {verdict['line']}: {verdict['reason'] or 'not supported'}"
                    for verdict in verdicts if not verdict["supported"]]
        self.show("CRITIC", f"{'; '.join(problems) or 'every line is backed up'}  ({seconds}s)")
        return problems

    def save_report(self, request, text, extra):
        """The Driver's only job here: write one new file in reports/. Plain code, no model."""
        self.reports.mkdir(exist_ok=True)
        target = self.reports / f"{self.thread.id}.md"
        with open(target, "x", encoding="utf-8") as handle:  # "x" refuses to overwrite.
            handle.write(f"# Report {self.thread.id}\n\n**You asked:** {request}\n\n{text}\n\n{extra}\n")
        self.thread.log("driver", "tool", tool="save_report", file=target.name)
        self.show("DRIVER", f"saved reports/{target.name}")
        return target.name


numbers = pages.numbers


def honest(cannot, known):
    """The Critic never sees this line, so code replaces it if it has an invented number or a false claim."""
    made_up = numbers(cannot) - numbers(known) or chat.claims_an_action(cannot)
    return "There's a part of this I can't do yet." if made_up else cannot


def check_draft(draft, facts, words):
    """Checks that need no judgment: every reading is covered, no number is invented,
    and no line is about the wrong thing."""
    problems = []
    if sorted(line["check"] for line in draft["lines"]) != sorted(facts):
        problems.append(f"write exactly one line for each of: {', '.join(facts)}")
    for line in draft["lines"]:
        extra = numbers(line["text"]) - numbers(facts.get(line["check"], {"reading": ""})["reading"])
        if extra:
            problems.append(f"{line['check']} uses a number that is not in its reading: {', '.join(sorted(extra))}")
        used = set(re.findall(r"[a-z]+", line["text"].lower()))
        for other, names in words.items():
            if other != line["check"] and used & names:
                problems.append(f"the {line['check']} line talks about {other}")
    extra = numbers(draft["headline"]) - numbers(" ".join(fact["reading"] for fact in facts.values()))
    if extra:
        problems.append(f"the headline uses a number that is not in the readings: {', '.join(sorted(extra))}")
    return problems
