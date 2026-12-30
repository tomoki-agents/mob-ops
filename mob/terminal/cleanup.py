"""Deletes old chats and their records, but keeps the numbers. Only the user can start this; no agent has it as a tool."""
import shutil
import subprocess
import time
from datetime import datetime

from ..engine import stats, thread
from ..session import session
from . import watch

DAYS = 3


def open_now():
    """Names of open sessions. If tmux can't say, stop: a guess could delete a chat that is in use."""
    if not shutil.which("tmux"):
        return []
    try:
        result = watch.tmux("list-sessions", "-F", "#{session_name}", check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise session.SessionError("I couldn't check which sessions are open, so I deleted nothing.") from exc
    nothing_running = "no server running" in result.stderr or "No such file" in result.stderr
    if result.returncode and not nothing_running:
        raise session.SessionError("I couldn't check which sessions are open, so I deleted nothing.")
    return result.stdout.split()


def last_used(*paths):
    """The newest change to any of these, looking inside folders."""
    times = []
    for path in paths:
        inside = [item for item in path.rglob("*") if item.is_file()] if path.is_dir() else []
        times += [item.stat().st_mtime for item in inside or [path]]
    return max(times)


def find(home, now=None):
    """Return (sessions, records) to delete: {name: (last used, requests)} and {number: [paths]}."""
    limit = (now or time.time()) - DAYS * 24 * 60 * 60
    opened, old, needed = open_now(), {}, set()
    for folder in sorted((home / "sessions").glob("*")):
        if folder.is_symlink() or not folder.is_dir() or not session.NAME.fullmatch(folder.name):
            continue  # Not made by mob-ops.
        chat = session.Session(home, folder.name)
        numbers = chat.threads() if chat.exists() else []
        used = last_used(folder)
        if folder.name in opened or used > limit:
            needed.update(numbers)
        else:
            old[folder.name] = (used, len(numbers))
    records = {}
    for path in [*(home / "threads").glob("*"), *(home / "reports").glob("*.md")]:
        number = path.stem
        right_kind = path.is_dir() if path.parent.name == "threads" else path.is_file()
        if number.isdecimal() and right_kind and not path.is_symlink() and number not in needed:
            records.setdefault(number, []).append(path)
    return old, {number: paths for number, paths in sorted(records.items()) if last_used(*paths) <= limit}


def count(number, word):
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def describe(old, records):
    lines = [f"Not used in the last {DAYS} days:", ""]
    for name, (used, requests) in old.items():
        day = datetime.fromtimestamp(used)
        lines.append(f"- {name}: {count(requests, 'request')}, last used {day:%b} {day.day}")
    if records:
        lines.append(f"- Logs, notes, and reports from {count(len(records), 'request')}")
    return "\n".join(lines + ["", "Open and newer sessions stay. Deleted chats can't be brought back.",
                             "I keep the numbers, such as tokens and time, but none of your words."])


def run(home, ask=input):
    """List what is old, and delete it only after a yes. Returns a message for the user."""
    old, records = find(home)
    if not old and not records:
        return f"Nothing to clean up. Everything is open or was used in the last {DAYS} days."
    print(describe(old, records) + "\n", flush=True)
    try:
        reply = ask("Delete these? Type yes: ")
    except EOFError:
        reply = ""
    if reply.strip().lower() not in ("yes", "y"):
        return "OK, nothing was deleted."
    with thread.one_at_a_time(home / "threads"):
        # Look again: a session may have been opened while the question was on screen.
        still_old, still_unused = find(home)
        names = [name for name in old if name in still_old]
        numbers = [number for number in records if number in still_unused]
        folders = [path for number in numbers for path in still_unused[number] if path.is_dir()]
        try:
            stats.keep(home, folders)
        except OSError as exc:
            raise session.SessionError(f"I couldn't save the numbers: {exc.strerror}. So I deleted nothing.") from exc
        try:
            # Sessions go first. If this stops halfway, the next clean-up finds the rest.
            for name in names:
                shutil.rmtree(home / "sessions" / name)
            for number in numbers:
                for path in still_unused[number]:
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
        except OSError as exc:
            raise session.SessionError(f"I couldn't delete everything: {exc.strerror}. "
                                       "Run it again to finish.") from exc
    done = f"Done. Deleted {count(len(names), 'session')} and the records of {count(len(numbers), 'request')}."
    return f"{done} Their numbers are in {stats.FILE}." if folders else done
