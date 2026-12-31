"""Runs one request. Plain code decides the order; the model only makes judgment calls."""
import hashlib
import json
import time
from typing import Dict

from ..domain import chat, found, pages, room, size
from ..domain import draft as drafts
from ..domain import plan as plans
from ..domain.checks import check_draft, claims_an_action, honest
from ..domain.forms import OutOfScope, fit
from ..domain.readings import CRITIC_FORM, critic_task, in_short, only_facts, plain, scout_form, scout_task
from ..domain.routing import BEFORE, HELPER, ITSELF, MOST_PARTS, NO_CAUSE, asking, joined, navigator_form, navigator_task, others, settle
from ..ports import AskModel, ReadRole, Record, Show, Skill
from . import job as jobs

BUDGET = 6          # model calls per request


class Stop(Exception):
    """The loop stopped itself. The message is shown to the user."""


class Mob:
    def __init__(self, thread: Record, ask: AskModel, role: ReadRole, skills: Dict[str, Skill], show: Show):
        self.thread, self.model, self.role, self.skills, self.show = thread, ask, role, skills, show
        self.calls, self.tokens, self.seen = 0, 0, set()
        self.passing = False    # True in a plan with a draft still to come: text goes to the Driver, not into a summary
        self.source = ""        # what the tools showed: readings, file text, or file names. A plan keeps this as found
        self.nothing = False    # True if a search found no file at all
        self.looked = ""        # which files a search found, for the chat note
        self.job = None         # the plan, if the request turned out to be a big job
        self.asked = ""         # the request with the chat note, to check that a size really came from the user
        self.memory = None      # one line about this request, for the chat note

    def ask(self, role, task, given, shape):
        """Call one worker with a fresh context: its role, its task, and only what it needs."""
        instructions = self.role(role)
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
        text, wish = size.wished(request)
        big = size.judge(text, wish)

        def answer():
            return self.needs_a_plan(text, big, note) if big.reasons else self.steps(text, self.look_first(), note, wish)
        return self.guard(request, answer)

    def look_first(self):
        return {name: skill.look() for name, skill in self.skills.items() if skill.LOOK_FIRST}

    def look_up(self, request, passing):
        """One slice of a plan: the same as a question in the chat, but it never starts a plan of its own."""
        self.passing = passing
        return self.steps(request, self.look_first(), "", "slice")

    stop = Stop     # for work outside this file that has to stop

    def guard(self, request, job):
        """Run a job that returns (message, result). Whatever happens, the log is finished and the user gets a message."""
        started = time.time()
        self.thread.log("user", "asked", text=request)
        try:
            message, result = job()
        except OutOfScope as exc:
            self.thread.log("code", "blocked", reason=str(exc))
            self.show("BLOCKED", str(exc))
            message, result = "One of my agents stepped outside its job, so I stopped. Nothing was changed.", "blocked"
        except Stop as exc:
            message, result = f"{exc} Nothing was changed.", "stopped"
        self.thread.log("code", "finished", result=result, calls=self.calls, tokens=self.tokens,
                        seconds=round(time.time() - started, 2), message=message)
        return message

    def needs_a_plan(self, request, big, note=""):
        """Stop before any work, and show a plan. Code decided that the job is big."""
        self.thread.log("code", "big job", reasons=big.reasons, firm=big.firm)
        self.job = jobs.make(self, request, big, note)
        self.memory = plans.short(self.job)
        self.thread.note(request, [f"A big job: {', '.join(big.reasons)}."], "Agree on the plan with the user.")
        return f"{plans.why(big)}\n\n{plans.show(self.job)}", "needs a plan"

    def steps(self, request, early, note, wish=""):
        asked = self.asked = f"{note}\n{request}" if note else request
        given = chat.given(f"{BEFORE}\n{note}\n\n" if note else "", request)
        plan, seconds = self.ask("navigator", navigator_task(self.skills), given, navigator_form(self.skills))
        said = typed = request
        if note:
            # Workers never see the chat, so they need the request spelled out.
            request = plan["meaning"] or request
            big = size.judge(request, wish)     # "Yes, write it" is only big once it is spelled out.
            if big.reasons:
                return self.needs_a_plan(request, big, note)
        recipe, checks = settle(self.skills, plan, note, said)
        parts, more = [], others(self.skills, plan)
        if recipe in self.skills:
            if not checks and all(name == ITSELF for name, _, _ in more):  # It picked a helper but nothing for it to look at.
                return self.answer_after_all(request, given)
            if more:  # Each part has its own question, so the words of one don't mix with the other.
                request = said = plan["meaning"] or request
            parts = [(recipe, checks, request)] if checks else []
        parts = joined(self.skills, parts + more)
        if len(parts) > MOST_PARTS and wish != "slice":
            return self.needs_a_plan(typed, size.Size([f"it has {len(parts)} separate parts"], True), note)
        parts = parts[:MOST_PARTS]
        # It sometimes lists every part under "more" and has nothing to say itself.
        silent = recipe in self.skills or (parts and not chat.clean(plan["answer"]))
        own = None if silent else self.reply(request, recipe, plan["answer"], seconds)
        if not parts:
            return own
        self.show("NAVIGATOR", asking(self.skills, parts))
        self.thread.note(asked, [asking(self.skills, parts)], "The Scout looks.")

        alone = len(parts) == 1 and not own
        sections, memories, extras, results = [], [], [], []
        if own:
            sections.append(own[0])
            memories.append(self.memory)
            results.append(own[1])  # One part came from memory, so the whole answer does not count as checked.
        for name, checks, question in parts:
            try:
                done = name != ITSELF and self.part(name, checks, question, said if alone else question, early)
            except Stop as exc:
                if alone:
                    raise
                done = [f"I couldn't do this part. {exc}"], "stopped", "", "It stopped."
            if not done:
                if name != ITSELF:
                    self.show("CODE", "that page doesn't cover it, so this is a normal question")
                if alone:
                    return self.answer_after_all(request, given)
                try:
                    text, result = self.answer_after_all(question, chat.given("", question))
                except Stop as exc:
                    text, result, self.memory = f"I couldn't do this part. {exc}", "stopped", f"Asked: {question} It stopped."
                sections.append(text)
                memories.append(self.memory)
                results.append(result)
                continue
            lines, result, extra, short = done
            text = "\n".join(lines)
            sections.append(text if alone else f"{self.skills[name].TITLE}\n{text}")
            memories.append(f"Asked: {question} Looked at: {', '.join(checks)}. Answer: {short}")
            results.append(result)
            extras.append(extra)
        text, extra = "\n\n".join(sections), "\n\n".join(filter(None, extras))
        self.memory = " ".join(memories)
        cannot = NO_CAUSE if plan["next"] == "cannot" and not own else \
            honest(chat.clean(plan["cannot"]), f"{asked}\n{text}")
        if cannot and not (more and HELPER.search(cannot)):  # It may say that another helper is needed. Code already asked it.
            self.memory += f" Could not do: {cannot}"
            text += f"\n\n{cannot}"
        report = self.save_report(asked.strip() if more else request, text, extra)
        self.thread.note(request, [asking(self.skills, parts), f"Report: {report}"], "Done.")
        if "```mermaid" in extra:
            text += f"\n\nThere's a diagram of this in report {self.thread.id}."
        return text, next((result for result in results if result != "checked"), "checked")

    def part(self, name, checks, request, said, early):
        """One helper's part. Returns (lines, result, the end of the report, a short version), or None if a page
        does not cover it. Readings stay out of the short version: they get old, and the model would repeat them."""
        skill = self.skills[name]
        if hasattr(skill, "read"):
            page = self.explain_page(skill, name, checks[0], skill.read, request)
            return page and (page[0], page[2], page[3], page[0][0])
        if hasattr(skill, "search"):
            lines, _, result, extra = self.look_for_files(skill, name, checks, request)
            return lines, result, extra, self.looked
        everything = early[name] if name in early else skill.look()
        facts = {check: everything[check] for check in checks}
        self.thread.save_facts(facts)
        self.thread.log("scout", "tool", tool=f"{name}.look", facts=facts)
        fits = room.answer(said, request, self.asked, facts, skill)
        # A plan keeps the readings, not the Scout's words, so the Critic can judge for itself. They are short, so they go first.
        lines = [f"- {skill.LABELS[check]}: {fact['reading']} [status: {fact['status']}]" for check, fact in facts.items()]
        before, self.source = self.source, "\n".join([f"Readings from {skill.SOURCE}:", *lines, *([fits] if fits else [])])
        self.keep(before)
        lines, _, result, extra = self.explain_readings(skill, request, facts, only_facts(said, request), fits)
        return lines, result, extra, in_short(facts)

    def keep(self, *texts):
        """Add what a tool showed, for a plan. Never the Scout's words."""
        self.source = "\n\n".join(filter(None, [self.source, *texts]))

    def answer_after_all(self, request, given):
        """A helper had nothing for this request, so the Navigator is asked again, now without helpers."""
        draft, seconds = self.ask("navigator", chat.task(self.skills), given, chat.FORM)
        return self.reply(request, draft["next"], draft["answer"], seconds)

    def reply(self, request, kind, answer, seconds):
        """The Navigator's own words, from what the model knows. Code marks an answer as not checked."""
        answer = chat.clean(answer) or "I don't have an answer to that."
        if claims_an_action(answer):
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

    def explain_readings(self, skill, request, facts, simple, fits=None):
        """Return (lines for the user, what was decided, result, the end of the report)."""
        readings = "\n".join(f"- {name}: {fact['reading']} [status: {fact['status']}]" for name, fact in facts.items())
        source = f"Readings:\n{readings}"
        extra = "## Readings\n\n" + "\n".join(f"- {name}: {fact['reading']} ({fact['status']})"
                                              for name, fact in facts.items())
        if fits:
            return [fits], "Code compared the two sizes.", "checked", extra
        if simple or all(fact["status"] == "unknown" for fact in facts.values()):    # Nothing to think about.
            return plain(facts, skill.LABELS), "The numbers were enough, so code answered.", "checked", extra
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

    def look_for_files(self, skill, recipe, checks, request):
        """Code does the finding. The Scout and the Critic step in only to explain what one file says."""
        try:
            wanted, files, stopped = skill.search(request)
        except (OSError, ValueError) as exc:
            raise Stop(f"I couldn't look there: {exc}.") from exc
        self.thread.log("scout", "tool", tool=f"{recipe}.search", wanted=wanted, matches=[item["file"] for item in files])
        self.nothing = not files
        if self.passing and files:
            return self.pass_on([item["file"] for item in files[:drafts.FILES]], skill.open_file, drafts.EACH)
        name = found.best(files) if "read" in checks else None
        page = self.explain_page(skill, recipe, name, skill.open_file, request) if name else None
        # Only names go in the chat note. Text from a file could try to trick the Navigator.
        self.looked = f"From {name}." if page else f"Found: {', '.join(item['file'] for item in files) or 'nothing'}."
        if page:
            lines, decision, result, extra = page
            return [*lines, "", f"From: {name}"], decision, result, extra
        lines = [chat.clean(line) for line in found.show(wanted, files, stopped)]
        if files:
            self.keep("\n".join(lines))
        return lines, "Code did the finding.", "checked", ""

    def explain_page(self, skill, recipe, name, read, request):
        """The same, for a skill that opens a page instead of taking readings. It may bring its own writer.
        Returns None if the page does not cover the request."""
        writer = getattr(skill, "WRITER", pages)
        if self.passing:
            return self.pass_on([name], read, drafts.FOUND)
        try:
            page = read(name)
        except (OSError, ValueError) as exc:
            raise Stop(f"I couldn't read that: {exc}.") from exc
        self.thread.log("scout", "tool", tool=f"{recipe}.read", page=name)
        draft = self.trusted_draft(request, f"{writer.LABEL}:\n{page}", writer.SCOUT_TASK, writer.FORM, writer.CRITIC_TASK,
                                   check=lambda draft: writer.check(draft, page), texts=writer.for_critic)
        source = f"Source: {name}"
        if draft and not writer.covers(draft):
            return None
        self.keep(f"From {name}:\n{page[:drafts.FOUND]}")
        if draft:
            return writer.show(draft, page), "The Critic and the code checks agree with the draft.", "checked", \
                f"{writer.extra(draft)}\n\n{source}".strip()
        self.show("CODE", "giving you a plain outline instead")
        return ["I couldn't write a version I trust, so here is a plain outline.", ""] + writer.outline(page), \
            "Two drafts were refused, so the user got an outline.", "outline only", source

    def pass_on(self, names, read, most):
        """Code reads, and the Driver gets the text itself. No summary in between, so nothing gets lost or made up."""
        texts = []
        for name in names:
            try:
                texts.append(f"From {name}:\n{read(name)[:most]}")
            except (OSError, ValueError) as exc:
                self.thread.log("scout", "tool", tool="read", page=name, problem=str(exc))
            else:
                self.thread.log("scout", "tool", tool="read", page=name)
        self.keep(*texts)
        self.nothing = not texts
        self.looked = f"Read: {', '.join(names)}."
        lines = ["I read this, and the Driver gets its text:", ""] + [f"- {name}" for name in names] if texts else \
            ["I found something, but couldn't read it."]
        return lines, "Code read it for the Driver.", "checked", ""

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
        name = self.thread.save_report(f"# Report {self.thread.id}\n\n**You asked:** {request}\n\n{text}\n\n{extra}\n")
        self.thread.log("driver", "tool", tool="save_report", file=name)
        self.show("DRIVER", f"saved reports/{name}")
        return name
