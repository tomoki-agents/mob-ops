"""The tmux window for a session. Panes only show what is in the logs; agents never talk through them."""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

from . import approved, color, session, stats

SOCKET = "mob-ops"      # its own tmux server, so it never touches the user's other sessions
PANES = {"activity": 45, "homelab": 30}  # beside the chat, then below that: the share each one takes, in percent
REPLAY = 3              # how many past requests the panes show when coming back
REFRESH = 30            # seconds between looks at the homelab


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
    """Create the window in the background: chat on the left, activity and the homelab on the right."""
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
        target, side = main, "-h"
        for role, share in PANES.items():
            target = tmux("split-window", "-d", side, "-l", f"{share}%", "-P", "-F", "#{pane_id}",
                          "-t", target, *run("--pane", role, name)).stdout.strip()
            tmux("set-option", "-p", "-t", target, "@role", role.upper())
            tmux("set-option", "-p", "-t", target, "@color", f"colour{color.QUIET}")
            side = "-v"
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
    if what == "tool" and "matches" in step:
        return [(f"  searched for: {' '.join(step['wanted']) or 'nothing'}", quiet)] + [(f"  {name}", None) for name in step["matches"]]
    if what == "tool" and "page" in step:
        return [(f"  opened the {step['page']} page", None)]
    if what == "tool":
        return [(f"saved {'' if step.get('tool') == 'save_draft' else 'reports/'}{step['file']}", None)]
    if what != "model call":
        return []
    try:
        answer = json.loads(step["output"])
        if step["who"] == "driver":     # The draft itself is in the chat.
            lines = [(f"  wrote a draft of {len(answer['text'].split())} words", None)]
        elif step["who"] == "critic" and "problems" in answer:
            lines = [(f"  {'SERIOUS' if one['serious'] else 'optional'}: {one['what']}", status["problem" if one["serious"] else "watch"])
                     for one in answer["problems"]] or [("  found no mistakes", status["ok"])]
        elif step["who"] == "scout" and answer.get("covered") is False:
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


def refused(step):
    """What plain code decided: (who, lines). Only the safety gate also says when all is well."""
    what, problem = step["what"], color.STATUS["problem"]
    if what == "safety gate":
        return "gate", [(f"refused: {text}", problem) for text in step["problems"]] or [(f"all checks passed for {step['file']}", color.STATUS["ok"])]
    if what in ("draft refused", "plan refused"):
        return "code", [(f"{what}: {text}", color.STATUS["watch"]) for text in step["problems"]]
    if what == "blocked":
        return "code", [(f"blocked: {step['reason']}", problem)]
    if what == "false claim":
        return "code", [("corrected: it said it did something, which it can't", color.STATUS["watch"])]
    if what == "big job":
        return "code", [(f"big job: {', '.join(step['reasons'])}", color.QUIET)]
    return "code", []


def feed(step):
    """The activity lines for one step: who did it, then what. Ends each request with one line of totals."""
    who, lines = step["who"], []
    if step["what"] == "finished":
        good = "ok" if step["result"] in ("checked", "answered", "no recipe", "needs a plan", "saved", "waiting for a yes") else \
            "watch" if step["result"] == "stopped by user" else "problem"
        spent = [f"{step['tokens']:,} tokens", f"{step['calls']} call{'' if step['calls'] == 1 else 's'}"]
        spent += [f"{step['seconds']}s"] if "seconds" in step else []
        who, lines = "done", [(f"{step['result']}  ({', '.join(spent)})", color.STATUS[good])]
    elif who == "navigator" and step["what"] == "model call":
        lines = [(f"done in {step['seconds']}s", color.QUIET)]     # The chat already shows what it decided.
    elif who == "code":
        who, lines = refused(step)
    elif who in color.AGENTS:
        lines = describe(step)
    return [(who if number == 0 else "", text, shade) for number, (text, shade) in enumerate(lines)]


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


def activity(session, folder):
    """Everything the workers do, in the order it happens."""
    shown = None
    for thread, step in steps(session, folder):
        if thread != shown:
            shown = thread
            print(color.paint(f"--- {thread} ---", color.QUIET), flush=True)
        for who, text, shade in feed(step):
            print(f"{color.paint(f'{who:<10}', color.AGENTS.get(who), bold=True)}{color.paint(clean(text), shade)}", flush=True)


def readings(skills, kept={}):
    """(label, reading, status) from every approved skill that takes readings. Plain code, no model.
    A skill with EVERY is looked at only that often, and its last reading is shown in between."""
    found = []
    for title, skill in skills.items():
        if not hasattr(skill, "look"):
            continue
        when, facts = kept.get(title, (None, None))
        if facts is None or time.monotonic() - when >= getattr(skill, "EVERY", 0):
            facts = skill.look()
            kept[title] = time.monotonic(), facts
        found += [(skill.LABELS[name], fact["reading"], fact["status"]) for name, fact in facts.items()]
    return found


def used(session, folder):
    """What this chat has used so far, from the logs that are still there."""
    done = [entry for entry in (stats.read(folder / number) for number in session.threads()) if entry["started"]]
    return len(done), sum(entry["tokens"] for entry in done)


def homelab(session, folder, skills):
    """Lines of (text, color) for the status pane."""
    lines = [(f"{label:<9} {reading}", color.STATUS[status]) for label, reading, status in readings(skills)]
    requests, tokens = used(session, folder)
    return lines + [("", None), (f"This chat {requests} request{'' if requests == 1 else 's'}, {tokens:,} tokens", None),
                    (f"Checked   {datetime.now():%H:%M}", color.QUIET)]


def status(session, folder, skills):
    """Redraw the status pane after each answer, and every so often in between. Never ends."""
    drawn, seen = 0.0, None
    while True:
        changed = session.file.stat().st_mtime if session.exists() else None
        if changed != seen or time.monotonic() - drawn >= REFRESH:
            text = "\n".join(color.paint(clean(line), shade) for line, shade in homelab(session, folder, skills))
            print(f"\033[2J\033[H{text}", end="", flush=True)
            drawn, seen = time.monotonic(), changed
        time.sleep(1)


def pane(session, folder, name):
    if name == "homelab":
        status(session, folder, approved.skills())
    else:
        activity(session, folder)
