"""The tmux view. It only shows what is in the thread's log; agents never talk through it."""
import json
import os
import shutil
import subprocess
import sys
import time

NAME = "mob-ops"        # its own tmux server, so it never touches the user's other sessions
PANES = ("scout", "critic", "driver", "totals")


class WatchError(Exception):
    """The message is shown to the user."""


def tmux(*command, check=True):
    return subprocess.run(["tmux", "-L", NAME, *command], capture_output=True, text=True, check=check)


def is_open():
    return tmux("has-session", "-t", NAME, check=False).returncode == 0


def build(program, question, last_thread, size=(140, 36)):
    """Create the window in the background: chat on the left, one pane per worker on the right."""
    def pane(role):
        return [sys.executable, str(program), "--pane", role, "--after", str(last_thread)]
    left = [sys.executable, str(program), "--left", "--", question]
    main = tmux("new-session", "-d", "-P", "-F", "#{pane_id}", "-s", NAME, "-c", str(program.parent),
                "-x", str(size[0]), "-y", str(size[1]), *left).stdout.strip()
    try:
        tmux("set-option", "-t", NAME, "status", "off")
        tmux("set-option", "-t", NAME, "mouse", "on")
        tmux("set-option", "-w", "-t", NAME, "pane-border-status", "top")
        tmux("set-option", "-w", "-t", NAME, "pane-border-format", " #{@role} ")
        tmux("set-option", "-p", "-t", main, "@role", "YOU + NAVIGATOR")
        target, side, share = main, "-h", 45
        for number, role in enumerate(PANES):
            target = tmux("split-window", "-d", side, "-l", f"{share}%", "-P", "-F", "#{pane_id}",
                          "-t", target, *pane(role)).stdout.strip()
            tmux("set-option", "-p", "-t", target, "@role", "TOKENS / TIME" if role == "totals" else role.upper())
            left_over = len(PANES) - number
            side, share = "-v", round(100 * (left_over - 1) / left_over)
        tmux("select-pane", "-t", main)
    except subprocess.CalledProcessError:
        close()
        raise


def close():
    tmux("kill-session", "-t", NAME, check=False)


def open_window(program, question, last_thread):
    """Build the window if needed, then show it. Returns when the user leaves it."""
    if not shutil.which("tmux"):
        raise WatchError("--watch needs tmux. You can install it with: brew install tmux")
    if os.environ.get("TMUX"):
        raise WatchError("You're already inside tmux. Open a normal terminal window and try again.")
    if not sys.stdout.isatty():
        raise WatchError("--watch needs a real terminal window.")
    if is_open():
        if question:
            raise WatchError("A watch window is already open. Go back to it with: mob-ops --watch")
    else:
        try:
            build(program, question, last_thread, shutil.get_terminal_size((140, 36)))
        except subprocess.CalledProcessError as exc:
            raise WatchError("tmux couldn't open the window. Try making the terminal bigger.") from exc
    subprocess.run(["tmux", "-L", NAME, "attach-session", "-t", NAME], check=False)


def left(program, question):
    """Run the question, then leave a prompt for more. Typing exit closes the whole window."""
    if question:
        subprocess.run([sys.executable, str(program), "--", question], check=False)
    print('Ask again with:  ./mob-ops "your question"\nClose this window with:  exit\n', flush=True)
    subprocess.run([os.environ.get("SHELL", "/bin/zsh"), "-i"], check=False)
    close()


def clean(text):
    """Drop control characters, so text from a model cannot move the cursor or hide output."""
    return "".join(c if c.isprintable() or c == "\n" else " " for c in str(text))


def describe(step):
    """Turn one log line into what a person watching wants to see, or None."""
    what = step["what"]
    if what == "started":
        return "working..."
    if what == "tool" and step["tool"] == "checkup.look":
        return "\n".join(f"  {name}: {fact['reading']}" for name, fact in step["facts"].items())
    if what == "tool":
        return f"saved reports/{step['file']}"
    if what != "model call":
        return None
    try:
        answer = json.loads(step["output"])
        if step["who"] == "scout":
            lines = [f"\"{answer['headline']}\""] + [f"  - {line['text']}" for line in answer["lines"]]
        else:
            lines = [f"  line {v['line']}: " + ("ok" if v["supported"] else f"NO, {v['reason']}")
                     for v in answer["verdicts"]]
    except (ValueError, KeyError, TypeError):
        lines = [step["output"]]
    return "\n".join(lines + [f"done in {step['seconds']}s"])


class Totals:
    def __init__(self):
        self.calls = self.tokens = 0
        self.seconds = 0.0

    def add(self, step):
        if step["what"] == "model call":
            self.calls += 1
            self.tokens += step["tokens_in"] + step["tokens_out"]
            self.seconds += step["seconds"]
            return f"{step['who']:<10} {step['tokens_in'] + step['tokens_out']:>5} tokens  {step['seconds']:>5}s"
        if step["what"] == "finished":
            return f"TOTAL      {self.tokens:>5} tokens  {step.get('seconds', round(self.seconds, 2)):>5}s" \
                   f"  ({self.calls} calls)\nresult: {step['result']}"
        return None


def steps(folder, after, wait=0.2):
    """Yield (thread id, step) for every thread newer than after, as they are written. Never ends."""
    current = after + 1
    while True:
        log = folder / f"{current:04d}" / "log.jsonl"
        while not log.exists():
            time.sleep(wait)
        with open(log, encoding="utf-8") as handle:
            part = ""
            while True:
                part += handle.readline()
                if part.endswith("\n"):
                    yield log.parent.name, json.loads(part)
                    part = ""
                elif (folder / f"{current + 1:04d}").exists():
                    break  # A newer request started, so this one is over.
                else:
                    time.sleep(wait)
        current += 1


def pane(folder, role, after):
    shown, totals = None, None
    for thread, step in steps(folder, after):
        if thread != shown:
            shown, totals = thread, Totals()
            print(f"--- {thread} ---", flush=True)
        text = totals.add(step) if role == "totals" else describe(step) if step["who"] == role else None
        if text:
            print(clean(text), flush=True)
