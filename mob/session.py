"""A named chat that can be closed and picked up again. Everything is in sessions/<name>/chat.jsonl."""
import json
import re
import shutil
import subprocess
from pathlib import Path

from . import color, model, request, thread

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,29}")
REMEMBERED = 3  # how many past requests the Navigator is told about
ROLL_AFTER = 10  # requests before offering a fresh session, and before offering again
GO, NOT_YET = {"go", "yes", "y"}, {"no", "n", "not yet"}
SHOWN = 20      # how much of the old chat to print when coming back
HELP = "/leave  step away, it keeps running\n/close  shut this session, the chat is saved\n/help   show this"


def command():
    """What the user should type: plain mob-ops once it is installed on the PATH."""
    found = shutil.which("mob-ops")
    here = Path(__file__).resolve().parent.parent / "mob-ops"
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

    def note(self):
        """Return a short note about the chat. It stays small however long the chat gets."""
        recent, before = format_note(self.memories()), self.handoff()
        return f"{before}\nRecent requests:\n{recent}" if before else recent

    def memories(self):
        return [entry["text"] for entry in self.history() if entry["who"] == "memory"][-REMEMBERED:]

    def handoff(self):
        """Return the handoff this session started from, or an empty string."""
        return self.handoff_file.read_text(encoding="utf-8") if self.handoff_file.exists() else ""

    def time_to_roll(self):
        """True once enough requests have passed since the start, or since the last offer."""
        count = 0
        for entry in self.history():
            count = 0 if entry["who"] == "roll" else count + (entry["who"] == "thread")
        return count >= ROLL_AFTER

    def offer_is_open(self):
        """True if the user has not replied to the offer yet, even after a close and resume."""
        history = self.history()
        return bool(history) and history[-1] == {"who": "roll", "text": "offered"}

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
    # The workers have their own panes, so the chat shows only the Navigator and problems.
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
        elif question.startswith("/"):
            print(HELP + "\n")
        elif len(question) > 2000:
            print("That's a bit long for me. Try a shorter question.\n")
        elif session.offer_is_open() and question.lower().strip(".! ") in GO | NOT_YET:
            reply_to_offer(session, question, move)
        elif question:
            answer(session, question)
            if session.time_to_roll():
                offer(session)


def tell(session, message):
    session.add("mob", message)
    say("mob", message)


def offer(session):
    """Ask about starting fresh. Nothing changes unless the user says go."""
    tell(session, f"We've covered a lot here, and I only remember the last {REMEMBERED} requests.\n"
                  "Want to start a fresh session? Say go, or just keep chatting.")
    session.add("roll", "offered")


def reply_to_offer(session, reply, move):
    session.add("you", reply)
    if reply.lower().strip(".! ") in GO:
        from . import handoff  # Here, because handoff also needs this file.
        print(color.paint("      (writing the handoff)", color.QUIET), flush=True)
        try:
            new = handoff.create(session, progress)
        except (KeyboardInterrupt, thread.Busy, model.ModelError) as exc:
            tell(session, f"{exc or 'Stopped.'} We're still in this session. Say go to try again.")
            session.add("roll", "offered")
            return
        session.add("roll", "go")
        try:
            move(new.name)
        except subprocess.CalledProcessError:
            tell(session, f"The handoff is saved, but I couldn't switch windows. Type /close, then run: "
                          f"{command()} {new.name}")
    else:
        session.add("roll", "not yet")
        tell(session, "OK, let's carry on.")


def answer(session, question):
    note = session.note()
    session.add("you", question)
    try:
        message, mob = request.run(session.home, question, progress, lambda number: session.add("thread", number), note)
        if mob.memory:
            session.add("memory", mob.memory)
    except KeyboardInterrupt:
        message = "Stopped. Nothing was changed."
        print()
    except (thread.Busy, model.ModelError) as exc:
        message = str(exc)
    print()
    tell(session, message)
