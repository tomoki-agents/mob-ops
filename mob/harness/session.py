"""A named chat that can be closed and picked up again. Everything is in sessions/<name>/chat.jsonl."""
import json
import re
import shutil
import subprocess
from pathlib import Path

from ..domain import edit, gate, plan, recall, size
from ..orchestration import job as jobs
from ..orchestration import saving
from ..orchestration.handoff import NOTHING
from . import color, drafts, model, request, thread

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,29}")
REMEMBERED = 3  # past requests that are always in the note; older ones only if they fit the question
# A chat is full a bit before a handoff would have to leave things out (see MOST and ROOM there).
ROLL_AFTER, FULL = 25, 12000    # requests, or characters of them, before offering a fresh session
ROLL_AGAIN, FULLER = 10, 4000   # and before offering again
GO, NOT_YET = {"go", "yes", "y"}, {"no", "n", "not yet"}
CHANGE = re.compile(r"(?:re-?plan|no)\b[\s,.:!-]*(.*)", re.IGNORECASE | re.DOTALL)
SHOWN = 20      # how much of the old chat to print when coming back
HELP = "/plan   put this before a request to plan it first\n/roll   start a fresh session, this one is saved\n/leave  step away, it keeps running\n/close  shut this session, the chat is saved\n/help   show this"


def command():
    """What the user should type: plain mob-ops once it is installed on the PATH."""
    found = shutil.which("mob-ops")
    here = Path(__file__).resolve().parent.parent.parent / "mob-ops"
    return "mob-ops" if found and Path(found).resolve() == here else "./mob-ops"


class SessionError(Exception):
    """The message is shown to the user."""


class Session:
    def __init__(self, home, name):
        if not NAME.fullmatch(name):
            raise SessionError("A session name is one word: small letters, numbers, and dashes, such as rental.\n"
                               f'For one quick question, use: {command()} --ask "your question"')
        self.name, self.home = name, home
        self.file = home / "sessions" / name / "chat.jsonl"
        self.handoff_file = self.file.with_name("handoff.md")

    def exists(self):
        return self.file.exists()

    def create(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.touch()
        text = self.file.read_bytes()
        if text and not text.endswith(b"\n"):  # A crash cut the last line off. Start on a fresh one.
            with open(self.file, "ab") as handle:
                handle.write(b"\n")

    def add(self, who, text):
        with open(self.file, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"who": who, "text": text}, ensure_ascii=False) + "\n")

    def history(self):
        """Return the chat so far. A half-written last line, from a crash, is skipped."""
        found = []
        for line in self.file.read_text(encoding="utf-8").split("\n"):
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
        return found

    def note(self, question=""):
        """Return a short note about the chat, with the older parts that fit the question. It stays small however long
        the chat gets. The most recent request is always the last line."""
        past = recall.find(question, recall.older(self.history(), REMEMBERED))
        recent, before = "\n".join(past + [format_note(self.memories())]), self.handoff()
        return f"{before}\nRecent requests:\n{recent}" if before else recent

    def memories(self):
        return [entry["text"] for entry in self.history() if entry["who"] == "memory"][-REMEMBERED:]

    def handoff(self):
        """Return the handoff this session started from, or an empty string."""
        return self.handoff_file.read_text(encoding="utf-8") if self.handoff_file.exists() else ""

    def time_to_roll(self):
        """True once the chat is getting full, and again when it has grown a good bit since the last offer."""
        count, size, most, room = 0, 0, ROLL_AFTER, FULL
        for entry in self.history():
            if entry["who"] == "roll":
                count, size, most, room = 0, 0, ROLL_AGAIN, FULLER
            elif entry["who"] == "thread":
                count += 1
            elif entry["who"] in ("you", "memory"):
                size += len(entry["text"][:500])
        return count >= most or size >= room

    def waiting(self):
        """What the chat is waiting for, even after a close and resume: an offer, a plan check, or nothing."""
        history = self.history()
        last = history[-1] if history else {"who": ""}
        return (last["who"], last["text"]) if last["who"] in ("roll", "plan", "job", "save") else None

    def job(self):
        """The big job that is still open, saved after every slice, or None."""
        saved = [entry["text"] for entry in self.history() if entry["who"] == "job"]
        return json.loads(saved[-1]) if saved and saved[-1] else None

    def save_job(self, job):
        """Remember where the job is. Without a job, or after its last slice, nothing is open any more."""
        self.add("job", json.dumps(job, ensure_ascii=False) if job and job["step"] < len(job["slices"]) else "")

    def draft(self):
        """The last finished draft, reviewed by the Critic, or None."""
        saved = [entry["text"] for entry in self.history() if entry["who"] == "draft"]
        return json.loads(saved[-1]) if saved else None

    def keep_draft(self, job):
        """Remember a finished draft with all it was made from, so it can still be changed."""
        kept = {name: job[name] for name in ("request", "goal", "found", "corrections", "unknown")}
        kept["serious"] = job.get("serious", [])    # A plan from before this was kept doesn't have it.
        self.add("draft", json.dumps({**kept, "text": job["draft"] + "\n"}, ensure_ascii=False))

    def draft_is_fresh(self):
        """True if nothing else was talked about since the draft. Saving it doesn't count."""
        after = []
        for entry in self.history():
            after = [] if entry["who"] == "draft" else after + [entry]
        return not any(entry["who"] == "memory" and not entry["text"].startswith("Asked: Save the draft.") for entry in after)

    def offer_is_open(self):
        return self.waiting() == ("roll", "offered")

    def threads(self):
        return [entry["text"] for entry in self.history() if entry["who"] == "thread"]


def format_note(lines):
    return "\n".join([f"- Earlier: {line}" for line in lines[:-1]] + [f"- Most recent: {line}" for line in lines[-1:]])


def saved(home):
    """Return the names of saved sessions, most recently used first."""
    files = sorted((home / "sessions").glob("*/chat.jsonl"), key=lambda file: file.stat().st_mtime, reverse=True)
    return [file.parent.name for file in files]


def name_tag(who):
    return color.paint(f"{who} >", color.AGENTS["navigator"] if who == "mob" else None, bold=True)


def say(who, text):
    first, *rest = text.split("\n")
    print("\n".join([f"{name_tag(who)} {first}"] + [f"      {line}" if line else "" for line in rest]) + "\n", flush=True)


def progress(who, text):
    # The workers show up in the activity pane, so the chat shows only the Navigator and problems.
    if who in ("NAVIGATOR", "CODE", "BLOCKED"):
        shade = color.QUIET if who == "NAVIGATOR" else color.STATUS["watch" if who == "CODE" else "problem"]
        print(color.paint(f"      ({text})", shade), flush=True)


def chat(session, leave, close, move):
    """Talk with the user until they close the session."""
    session.create()
    talk = [entry for entry in session.history() if entry["who"] in ("you", "mob")]
    print(color.paint(f"Session: {session.name}   Type /help for commands.\n", color.QUIET), flush=True)
    for entry in talk[-SHOWN:]:
        say(entry["who"], entry["text"])
    while True:
        try:
            question = input(f"{name_tag('you')} ").strip()
        except KeyboardInterrupt:
            print("\nTo step away, type /leave. To shut this session, type /close.")
            continue
        except EOFError:
            print()
            leave()
            continue
        if question == "/close":
            return close()
        if question == "/leave":
            leave()
        elif question == "/roll":
            if session.job():
                say("mob", "A plan is still open. Finish it or say \"stop\" first, so it doesn't get lost.")
            elif session.threads():
                roll(session, question, move)
            else:  # Only shown, not saved, so a plan that is waiting for a reply keeps waiting.
                say("mob", "There's nothing to hand over yet. Ask me something first.")
        elif question.startswith("/plan ") and question[6:].strip():
            answer(session, question)
        elif question == "/plan":
            say("mob", "Put your request after it, such as: /plan tidy my homelab notes")
        elif question.startswith("/"):
            print(HELP + "\n")
        elif len(question) > 2000:
            print("That's a bit long for me. Try a shorter question.\n")
        elif session.offer_is_open() and question.lower().strip(".! ") in GO | NOT_YET:
            reply_to_offer(session, question, move)
        elif question and reply_about_saving(session, question):
            pass
        elif question and session.job() and reply_to_job(session, question):
            pass
        elif question and reply_with_a_change(session, question):
            pass
        elif question:
            if not (session.waiting() or ("",))[0] == "plan" or not reply_to_plan(session, question):
                answer(session, question)
            if session.time_to_roll() and not session.job():    # Both wait for a "go", so never at the same time.
                offer(session)


def tell(session, message):
    session.add("mob", message)
    say("mob", message)


def offer(session):
    """Ask about starting fresh. Nothing changes unless the user says go."""
    tell(session, "This chat is getting full, so I may start to miss older parts.\n"
                  "Type /roll to start a fresh session with a short handoff, or just keep chatting.")
    session.add("roll", "offered")


def reply_to_plan(session, reply):
    """Handle go, re-plan, or a correction. Returns False if the user just asked something else."""
    from . import fresh_session  # Here, because it also needs this file.
    change = CHANGE.fullmatch(reply)
    if session.waiting() == ("plan", "change"):
        correction = reply
    elif reply.lower().strip(".! ") in GO:
        draft = fresh_session.load(session)["draft"]
        if draft and draft["next"] != NOTHING:
            answer(session, draft["next"], said=reply)
        else:
            session.add("you", reply)
            tell(session, "Great. What would you like to look at first?")
        return True
    elif change:
        correction = change.group(1).strip()
    else:
        return False
    session.add("you", reply)
    if not correction:
        tell(session, "What should I change?")
        session.add("plan", "change")
        return True
    print(color.paint("      (changing the plan)", color.QUIET), flush=True)
    try:
        tell(session, fresh_session.correct(session, correction, progress))
        session.add("plan", "check")
    except (KeyboardInterrupt, thread.Busy, model.ModelError) as exc:
        tell(session, f"{exc or 'Stopped.'} The plan is unchanged. What should I change?")
        session.add("plan", "change")
    return True


KEEP = "To change the draft, just tell me how. To keep it as a file, say \"save it\"."


def ask_for_go(job):
    text = f"Say \"go\" to start slice {job['step'] + 1}, tell me what to change, or say \"stop\"."
    return text if job["firm"] or job["step"] else f"{text}\nFor a quick answer without the plan, say \"just answer\"."


def reply_to_job(session, reply):
    """Handle a reply while a plan is open. Returns False if the user just asked something else; the plan stays open."""
    job, history = session.job(), session.history()
    fresh = [entry["who"] for entry in history[-2:]] == ["job", "mob"]
    if size.wished(reply) == ("", "answer"):
        if job["firm"] or job["step"]:
            session.add("you", reply)
            tell(session, "I can't skip the plan for this one, because it changes something, touches something critical, "
                          "or is already under way.\n" + ask_for_go(job))
        else:
            session.save_job(None)
            answer(session, f"just answer: {job['request']}", said=reply)
        return True
    meaning, correction = plan.meant(reply, fresh)
    if meaning == "aside":
        return False
    if meaning == "change" and not correction:
        session.add("you", reply)
        session.save_job(job)       # So the next reply counts as the change.
        tell(session, "What should I change?")
        return True
    session.add("you", reply)
    if meaning == "stop":
        session.save_job(None)
        tell(session, "OK, I dropped the plan. Nothing was changed.")
        return True

    def run(mob):
        return mob.guard(reply, lambda: jobs.work(mob, job) if meaning == "go" else jobs.change(mob, job, correction))
    try:
        message, mob = request.work(session.home, run, progress, lambda number: session.add("thread", number))
        if mob.memory:
            session.add("memory", mob.memory)
    except KeyboardInterrupt:
        message = "Stopped. Nothing was changed, and the plan is still where it was."
        job = session.job()
    except (thread.Busy, model.ModelError) as exc:
        message, job = str(exc), session.job()
    print()
    tell(session, message)
    session.save_job(job)
    finished = not session.job()
    if finished and job["draft"]:
        session.keep_draft(job)
    tell(session, ask_for_go(job) if not finished else "That was the last slice, so the plan is finished."
         + ("\n" + KEEP if job["draft"] else ""))
    return True


def reply_about_saving(session, reply):
    """Handle "save it", and the yes or no after it. Returns False if this is about something else.
    Only a plain yes right after the question counts, and it is good for that one file."""
    waiting = session.waiting()
    plain = reply.lower().strip(".! ")
    if waiting and waiting[0] == "save" and plain in gate.YES | gate.NO:
        session.add("you", reply)
        if plain in gate.NO:
            tell(session, "OK, I didn't save it. The draft is still here.")
            return True
        tell(session, at_the_gate(session, reply, saving.save, json.loads(waiting[1]))[0])
        return True
    name = gate.asked_to_save(reply)
    if name is None:
        return False
    session.add("you", reply)
    draft = session.draft()
    if session.job():
        tell(session, "The plan isn't finished, so the Critic may not have seen the draft yet.\n" + ask_for_go(session.job()))
    elif not draft:
        tell(session, "There's no finished draft to save. Ask me to write something first, such as: write a guide to naming cats")
    else:
        name = gate.tidy(name) if name else saving.free_name(drafts, gate.name_for(draft["goal"]))
        asked = {"name": name, "text": draft["text"]}
        message, result = at_the_gate(session, reply, saving.offer, {**asked, "serious": draft.get("serious", [])})
        tell(session, message)
        if result == saving.ASKING:
            session.add("save", json.dumps(asked, ensure_ascii=False))
    return True


def reply_with_a_change(session, reply):
    """Handle "make it shorter" about a finished draft. Returns False if this is about something else."""
    draft = session.draft()
    if not draft or session.job() or not edit.wanted(reply, session.draft_is_fresh()):
        return False
    session.add("you", reply)
    job = {"request": draft["goal"], "found": [], "corrections": [], "unknown": [], **draft, "draft": draft["text"].strip()}
    results = []

    def work(mob):
        def run():
            results.append(jobs.change_draft(mob, job, reply))
            return results[0]
        return mob.guard(reply, run)
    try:
        message, mob = request.work(session.home, work, progress, lambda number: session.add("thread", number))
        if mob.memory:
            session.add("memory", mob.memory)
    except KeyboardInterrupt:
        message = "Stopped. The draft is as it was."
    except (thread.Busy, model.ModelError) as exc:
        message = f"{exc} The draft is as it was."
    print()
    tell(session, message)
    if results:     # Only a change that was finished counts. Otherwise the old draft stays the last one.
        session.keep_draft(job)
        tell(session, KEEP)
    return True


def at_the_gate(session, said, step, asked):
    """Run one step of saving as its own request, so the log and the activity pane show what the gate decided."""
    results = []

    def job(mob):
        def run():
            results.append(step(mob, drafts, **asked))
            return results[0]
        return mob.guard(said, run)
    try:
        message, mob = request.work(session.home, job, progress, lambda number: session.add("thread", number))
    except thread.Busy as exc:
        return f"{exc} Nothing was saved.", "stopped"
    if mob.memory:
        session.add("memory", mob.memory)
    return message, results[0][1] if results else "stopped"


def roll(session, said, move):
    """Write the handoff and move to the new session. If that fails, stay in this one."""
    from . import fresh_session  # Here, because it also needs this file.
    session.add("you", said)
    print(color.paint("      (writing the handoff)", color.QUIET), flush=True)
    try:
        new = fresh_session.create(session, progress)
    except (KeyboardInterrupt, thread.Busy, model.ModelError) as exc:
        tell(session, f"{exc or 'Stopped.'} We're still in this session. Type /roll to try again.")
        session.add("roll", "offered")
        return
    session.add("roll", "go")
    try:
        move(new.name)
    except subprocess.CalledProcessError:
        tell(session, f"The handoff is saved, but I couldn't switch windows. Type /close, then run: "
                      f"{command()} {new.name}")


def reply_to_offer(session, reply, move):
    """A plain go or no also works, right after an offer."""
    if reply.lower().strip(".! ") in GO:
        return roll(session, reply, move)
    session.add("you", reply)
    session.add("roll", "not yet")
    tell(session, "OK, let's carry on.")


def answer(session, question, said=None):
    note, job = session.note(question), None
    session.add("you", said or question)
    try:
        message, mob = request.run(session.home, question, progress, lambda number: session.add("thread", number), note)
        if mob.memory:
            session.add("memory", mob.memory)
        job = mob.job
    except KeyboardInterrupt:
        message = "Stopped. Nothing was changed."
        print()
    except (thread.Busy, model.ModelError) as exc:
        message = str(exc)
    print()
    tell(session, message)
    if job:
        if session.job():
            tell(session, "This takes the place of the plan that was open.")
        session.save_job(job)
        tell(session, ask_for_go(job))
    elif session.job():
        open_job = session.job()
        print(color.paint(f"      (Your plan is still open. Say go for slice {open_job['step'] + 1}.)\n", color.QUIET), flush=True)
