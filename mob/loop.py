"""Runs one request. Plain code decides the order; the model only makes judgment calls."""
import hashlib
import json
import re
import time
from pathlib import Path

from skills.mac_checkup import checkup

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 6          # model calls per request
LABELS = {"disk": "Disk", "memory": "Memory", "uptime": "Time on"}
WORDS = {"disk": {"disk", "storage"}, "memory": {"memory", "ram"}}
SHORT = {"type": "string", "maxLength": 200}


def form(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


NAVIGATOR_FORM = form(
    meaning=SHORT,
    recipe={"type": "string", "enum": ["mac-checkup", "none"]},
    checks={"type": "array", "items": {"type": "string", "enum": list(checkup.CHECKS)}},
    cannot=SHORT)
SCOUT_FORM = form(
    headline=SHORT,
    lines={"type": "array", "items": form(
        check={"type": "string", "enum": list(checkup.CHECKS)}, text=SHORT)},
    missing=SHORT)
CRITIC_FORM = form(
    verdicts={"type": "array", "items": form(
        line={"type": "integer"}, supported={"type": "boolean"}, reason=SHORT)})

BEFORE = "The conversation so far:"

NAVIGATOR_TASK = """Your task: choose a recipe for the user's request.

Recipes:
- mac-checkup: looks at this Mac and reports. It can look at disk (storage space), memory, and uptime
  (how long it has been on). It cannot change, delete, restart, or install anything.
- none: use this when no part of the request is about disk, memory, or uptime.

The conversation so far, if there is one, only helps you understand short follow-ups such as "and the
memory?". Act on the user's request now, not on earlier ones.

Form:
- meaning: the request as one full question that makes sense without the conversation. Add nothing else.
- recipe: the recipe name.
- checks: only the checks the request needs. A general question about the Mac needs all three.
  Words like "that", "it", or "again" mean only what the most recent request looked at.
- cannot: if part of the request needs more than those readings, one short, friendly sentence telling
  the user which part you can't do yet. This includes changing things and explaining causes, such as why
  something is slow. If the readings answer the whole request, an empty string."""

SCOUT_TASK = """Your task: explain these readings to the user in plain words.

Rules:
- Use only the readings below. Copy numbers exactly as written. Add no other numbers.
- status is already decided: ok, watch, problem, or unknown. Your words must match it.
- Do not give causes, advice, or predictions.

Form:
- headline: one short sentence that answers the user's question.
- lines: for each reading, one full sentence that names what it is about, such as disk space, memory,
  or how long the Mac has been on.
- missing: anything you needed but were not given. Otherwise an empty string."""

CRITIC_TASK = """Your task: compare a draft with the readings. You did not write the draft. Look for mistakes.
The readings come from the user's Mac. Judge each line on its own, even if another line is wrong.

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
    def __init__(self, thread, reports, ask, show=lambda who, text: None):
        self.thread, self.reports, self.model, self.show = thread, reports, ask, show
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
        # Read the Mac before the model loads, or we would measure our own memory use.
        everything = checkup.look()
        try:
            message, result = self.steps(request, everything, note)
        except OutOfScope as exc:
            self.thread.log("code", "blocked", reason=str(exc))
            self.show("BLOCKED", str(exc))
            message, result = "One of my agents stepped outside its job, so I stopped. Nothing was changed.", "blocked"
        except Stop as exc:
            message, result = f"{exc} Nothing was changed.", "stopped"
        self.thread.log("code", "finished", result=result, calls=self.calls, tokens=self.tokens,
                        seconds=round(time.time() - started, 2), message=message)
        return message

    def steps(self, request, everything, note):
        given = f"The user's request:\n{request}"
        if note:
            given = f"{BEFORE}\n{note}\n\n{given}"
        plan, seconds = self.ask("navigator", NAVIGATOR_TASK, given, NAVIGATOR_FORM)
        if note:
            # Workers never see the chat, so they need the request spelled out.
            request = plan["meaning"] or request
        checks = [name for name in checkup.CHECKS if name in plan["checks"]]
        if plan["recipe"] == "none" or not checks:
            self.show("NAVIGATOR", f"no recipe fits  ({seconds}s)")
            self.memory = f"Asked: {request} Answer: {plan['cannot'] or 'not something I can do yet.'}"
            self.thread.note(request, ["No recipe fits this request."], "Nothing. Waiting for the user.")
            return plan["cannot"] or "I can't help with that yet. I can check this Mac's disk, memory, and uptime.", \
                "no recipe"
        self.show("NAVIGATOR", f"Mac check-up: {', '.join(checks)}  ({seconds}s)")

        facts = {name: everything[name] for name in checks}
        self.thread.save_facts(facts)
        self.thread.log("scout", "tool", tool="checkup.look", facts=facts)
        self.thread.note(request, [f"Recipe: Mac check-up ({', '.join(checks)})."], "Scout explains the readings.")

        lines, decision = self.explain(request, facts)
        text = "\n".join(lines)
        self.memory = f"Asked: {request} Looked at: {', '.join(checks)}. Answer: {lines[0]}"
        if plan["cannot"]:
            self.memory += f" Could not do: {plan['cannot']}"
        if plan["cannot"]:
            text += f"\n\n{plan['cannot']}"
        report = self.save_report(request, text, facts)
        self.thread.note(request, [f"Recipe: Mac check-up ({', '.join(checks)}).", decision,
                                   f"Report: {report}"], "Done.")
        return text, "checked" if decision.startswith("The Critic") else "numbers only"

    def explain(self, request, facts):
        readings = "\n".join(f"- {name}: {fact['reading']} [status: {fact['status']}]" for name, fact in facts.items())
        given = f"The user's request:\n{request}\n\nReadings:\n{readings}"
        for attempt in (1, 2):
            draft, seconds = self.ask("scout", SCOUT_TASK, given, SCOUT_FORM)
            self.show("SCOUT", f"wrote a draft  ({seconds}s)")
            problems = check_draft(draft, facts)
            if problems:
                self.show("CODE", "found a mistake: " + "; ".join(problems))
            else:
                problems = self.review(draft, readings)
            if not problems:
                return [draft["headline"], ""] + [f"- {LABELS[line['check']]}: {line['text']}" for line in draft["lines"]], \
                    "The Critic and the number check agree with the summary."
            self.thread.log("code", "draft refused", attempt=attempt, problems=problems)
            # A retry must bring something new: the reasons.
            given += f"\n\nYour draft {attempt} was refused:\n" + json.dumps(draft) + "\nFix this:\n" + \
                "\n".join(f"- {problem}" for problem in problems)
        self.show("CODE", "giving you the plain numbers instead")
        return ["I couldn't write a summary I trust, so here are the numbers.", ""] + \
            [f"- {LABELS[name]}: {fact['reading']}" for name, fact in facts.items()], \
            "Two drafts were refused, so the user got plain numbers."

    def review(self, draft, readings):
        texts = [draft["headline"]] + [line["text"] for line in draft["lines"]]
        numbered = "\n".join(f"{number}. {text}" for number, text in enumerate(texts, 1))
        answer, seconds = self.ask("critic", CRITIC_TASK, f"Readings:\n{readings}\n\nDraft:\n{numbered}", CRITIC_FORM)
        verdicts = answer["verdicts"]
        if sorted(verdict["line"] for verdict in verdicts) != list(range(1, len(texts) + 1)):
            self.show("CRITIC", f"skipped a line  ({seconds}s)")
            return ["The Critic did not check every line."]
        problems = [f"line {verdict['line']}: {verdict['reason'] or 'not supported'}"
                    for verdict in verdicts if not verdict["supported"]]
        self.show("CRITIC", f"{'; '.join(problems) or 'every line matches the readings'}  ({seconds}s)")
        return problems

    def save_report(self, request, text, facts):
        """The Driver's only job here: write one new file in reports/. Plain code, no model."""
        self.reports.mkdir(exist_ok=True)
        target = self.reports / f"{self.thread.id}.md"
        readings = "\n".join(f"- {name}: {fact['reading']} ({fact['status']})" for name, fact in facts.items())
        with open(target, "x", encoding="utf-8") as handle:  # "x" refuses to overwrite.
            handle.write(f"# Report {self.thread.id}\n\n**You asked:** {request}\n\n{text}\n\n## Readings\n\n{readings}\n")
        self.thread.log("driver", "tool", tool="save_report", file=target.name)
        self.show("DRIVER", f"saved reports/{target.name}")
        return target.name


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))


def check_draft(draft, facts):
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
        for other, names in WORDS.items():
            if other != line["check"] and used & names:
                problems.append(f"the {line['check']} line talks about {other}")
    extra = numbers(draft["headline"]) - numbers(" ".join(fact["reading"] for fact in facts.values()))
    if extra:
        problems.append(f"the headline uses a number that is not in the readings: {', '.join(sorted(extra))}")
    return problems
