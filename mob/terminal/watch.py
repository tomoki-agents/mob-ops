"""The tmux window for a session. Panes only show what is in the logs; agents never talk through them."""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

from .. import color
from ..session import session

SOCKET = "mob-ops"      # its own tmux server, so it never touches the user's other sessions
PANES = ("scout", "critic", "driver", "totals")
REPLAY = 3              # how many past requests the panes show when coming back


class WatchError(Exception):
    """The message is shown to the user."""


def tmux(*command, check=True):
    return subprocess.run(["tmux", "-L", SOCKET, *command], capture_output=True, text=True, check=check)


def is_open(name):
    return tmux("has-session", "-t", f"={name}", check=False).returncode == 0


def all_open():
    return tmux("list-sessions", "-F", "#{session_name}", check=False).stdout.split()


def choices(home, action):
    """Lines of name:description for the Tab key. Only open sessions can be closed."""
    opened, lines = all_open() if shutil.which("tmux") else [], []
    for name in session.saved(home):
        if name in opened:
            lines.append(f"{name}:open now")
        elif action == "resume" and session.NAME.fullmatch(name):
            day = datetime.fromtimestamp((home / "sessions" / name / "chat.jsonl").stat().st_mtime)
            lines.append(f"{name}:closed, last used {day:%b} {day.day}")
    return lines


def build(program, name, size=(140, 36)):
    """Create the window in the background: chat on the left, one pane per worker on the right."""
    def run(*options):
        return [sys.executable, str(program), *options]
    main = tmux("new-session", "-d", "-P", "-F", "#{pane_id}", "-s", name, "-c", str(program.parent),
                "-x", str(size[0]), "-y", str(size[1]), *run("--chat", name)).stdout.strip()
    try:
        tmux("set-option", "-t", main, "status", "off")
        tmux("set-option", "-t", main, "mouse", "on")
        tmux("set-option", "-w", "-t", main, "pane-border-status", "top")
        tmux("set-option", "-w", "-t", main, "pane-border-format", " #[fg=#{@color},bold]#{@role}#[default] ")
        tmux("set-option", "-w", "-t", main, "pane-active-border-style", "default")
        tmux("set-option", "-p", "-t", main, "@role", f"{name.upper()}: YOU + NAVIGATOR")
        tmux("set-option", "-p", "-t", main, "@color", f"colour{color.AGENTS['navigator']}")
        target, side, share = main, "-h", 45
        for number, role in enumerate(PANES):
            target = tmux("split-window", "-d", side, "-l", f"{share}%", "-P", "-F", "#{pane_id}",
                          "-t", target, *run("--pane", role, name)).stdout.strip()
            tmux("set-option", "-p", "-t", target, "@role", "TOKENS / TIME" if role == "totals" else role.upper())
            tmux("set-option", "-p", "-t", target, "@color", f"colour{color.AGENTS[role]}")
            left_over = len(PANES) - number
            side, share = "-v", round(100 * (left_over - 1) / left_over)
        tmux("select-pane", "-t", main)
    except subprocess.CalledProcessError:
        close(name)
        raise


def close(name):
    tmux("kill-session", "-t", f"={name}", check=False)


def move(program, old, new):
    """Open the new session, bring along whoever is watching the old one, then close the old one."""
    size = tmux("display-message", "-p", "-t", f"={old}:", "#{window_width} #{window_height}").stdout.split()
    build(program, new, size)
    for client in tmux("list-clients", "-t", f"={old}", "-F", "#{client_name}").stdout.split():
        tmux("switch-client", "-c", client, "-t", f"={new}")
    close(old)


def leave(name):
    tmux("detach-client", "-s", f"={name}", check=False)


def need_tmux():
    if not shutil.which("tmux"):
        raise WatchError("Sessions need tmux. You can install it with: brew install tmux")


def open_window(program, name):
    """Build the window if needed, then show it. Returns when the user leaves it."""
    need_tmux()
    if os.environ.get("TMUX"):
        raise WatchError("You're already inside tmux. Open a normal terminal window and try again.")
    if not sys.stdout.isatty():
        raise WatchError("A session needs a real terminal window.")
    if not is_open(name):
        try:
            build(program, name, shutil.get_terminal_size((140, 36)))
        except subprocess.CalledProcessError as exc:
            raise WatchError("tmux couldn't open the window. Try making the terminal bigger.") from exc
    subprocess.run(["tmux", "-L", SOCKET, "attach-session", "-t", f"={name}"], check=False)


def clean(text):
    """Drop control characters, so text from a model cannot move the cursor or hide output."""
    return "".join(c if c.isprintable() or c == "\n" else " " for c in str(text))


def describe(step):
    """Turn one log line into (text, color) lines for the person watching."""
    what, quiet, status = step["what"], color.QUIET, color.STATUS
    if what == "started":
        return [("working...", quiet)]
    if what == "tool" and "facts" in step:
        return [(f"  {name}: {fact['reading']} [{fact['status']}]", status[fact["status"]])
                for name, fact in step["facts"].items()]
    if what == "tool" and "page" in step:
        return [(f"  opened the {step['page']} page", None)]
    if what == "tool":
        return [(f"saved reports/{step['file']}", None)]
    if what != "model call":
        return []
    try:
        answer = json.loads(step["output"])
        if step["who"] == "scout" and answer.get("covered") is False:
            lines = [("  this page doesn't cover it", None)]
        elif step["who"] == "scout" and "bluf" in answer:
            lines = [(f"\"{answer['bluf']}\"", None)] + [(f"  - {text}", None) for text in answer["points"]]
        elif step["who"] == "scout" and "headline" not in answer:
            lines = [(f"  {name.replace('_', ' ')}: {text}", None) for name, text in answer.items() if text]
        elif step["who"] == "scout":
            lines = [(f"\"{answer['headline']}\"", None)] + [(f"  - {line['text']}", None) for line in answer["lines"]]
        else:
            lines = [(f"  line {v['line']}: ok", status["ok"]) if v["supported"] else
                     (f"  line {v['line']}: NO, {v['reason']}", status["problem"]) for v in answer["verdicts"]]
    except (ValueError, KeyError, TypeError):
        lines = [(step["output"], status["problem"])]
    return lines + [(f"done in {step['seconds']}s", quiet)]


class Totals:
    def __init__(self):
        self.calls = self.tokens = 0
        self.seconds = 0.0

    def add(self, step):
        if step["what"] == "model call":
            used = step["tokens_in"] + step["tokens_out"]
            self.calls += 1
            self.tokens += used
            self.seconds += step["seconds"]
            return [(f"{step['who']:<10} {used:>5} tokens  {step['seconds']:>5}s", color.AGENTS[step["who"]])]
        if step["what"] == "finished":
            result = step["result"]
            good = "ok" if result in ("checked", "answered", "no recipe") else "watch" if result == "stopped by user" else "problem"
            return [(f"TOTAL      {self.tokens:>5} tokens  {step.get('seconds', round(self.seconds, 2)):>5}s"
                     f"  ({self.calls} calls)", None), (f"result: {result}", color.STATUS[good])]
        return []


def follow(file, wait=0.2):
    """Yield each line of a growing file, and None whenever there is nothing new. Never ends."""
    while not file.exists():
        yield None
        time.sleep(wait)
    part = ""
    with open(file, encoding="utf-8") as handle:
        while True:
            part += handle.readline()
            if part.endswith("\n"):
                line, part = part, ""
                try:
                    yield json.loads(line)
                except ValueError:
                    continue  # A crash cut this line off.
            else:
                yield None
                time.sleep(wait)


def steps(session, folder):
    """Yield (thread id, step) for the session's last few requests, then for new ones."""
    skip = max(0, len(session.threads()) - REPLAY)
    for entry in follow(session.file):
        if entry is None or entry["who"] != "thread":
            continue
        if skip:
            skip -= 1
            continue
        for step in follow(folder / entry["text"] / "log.jsonl"):
            if step is not None:
                yield entry["text"], step
                if step["what"] == "finished":
                    break
            elif session.threads()[-1] != entry["text"]:
                break  # It crashed, or its log was deleted, and a newer request has started.


def pane(session, folder, role):
    shown, totals = None, None
    for thread, step in steps(session, folder):
        if thread != shown:
            shown, totals = thread, Totals()
            print(color.paint(f"--- {thread} ---", color.QUIET), flush=True)
        lines = totals.add(step) if role == "totals" else describe(step) if step["who"] == role else []
        for text, shade in lines:
            print(color.paint(clean(text), shade), flush=True)
