"""Keeps the numbers from old requests: tokens, time, and results. Never what was said."""
import json
import os
import re

FILE = "stats.jsonl"
COUNTS = ("tokens_in", "tokens_out", "seconds", "handed_over")


def word(value, pattern=r"[a-z][a-z0-9 ,_-]{0,39}"):
    """A short label that code wrote, such as a role or a result. Anything else is dropped."""
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else None


def number(value):
    return value if type(value) in (int, float) else 0


def read(folder):
    """Return the numbers from one request's log. Only the fields named here are copied, so no text gets in."""
    steps = []
    log = folder / "log.jsonl"
    for line in log.read_text(encoding="utf-8", errors="replace").split("\n") if log.exists() else []:
        try:
            step = json.loads(line)
        except ValueError:
            continue  # Half-written, from a crash.
        if isinstance(step, dict):
            steps.append(step)
    calls = [step for step in steps if step.get("what") == "model call"]
    looks = [step for step in steps if step.get("what") == "tool" and (isinstance(step.get("facts"), dict) or "page" in step)]
    opened = list(looks[0].get("facts") or [looks[0].get("page")]) if looks else []
    end = next((step for step in steps if step.get("what") == "finished"), {})
    return {
        "id": folder.name,
        "started": word(steps[0].get("time"), r"[0-9TZ:-]{20}") if steps else None,
        "result": word(end.get("result")) or "unfinished",
        "seconds": number(end.get("seconds")),
        "tokens": sum(number(call.get("tokens_in")) + number(call.get("tokens_out")) for call in calls),
        "refused": sum(step.get("what") == "draft refused" for step in steps),
        "skill": word(str(looks[0].get("tool")).split(".")[0]) if looks else None,
        "checks": [name for name in opened if word(name)],
        "calls": [{"who": word(call.get("who")), **{name: number(call.get(name)) for name in COUNTS},
                   "instructions": word(call.get("instructions"), r"[0-9a-f]{12}")} for call in calls]}


def key(entry):
    """Numbers start again at 0001 after a full clean-up, so the time is needed too."""
    return entry.get("id"), entry.get("started")


def saved(home):
    """Return the requests that earlier clean-ups saved. A half-written line is skipped."""
    found, file = [], home / FILE
    for line in file.read_text(encoding="utf-8", errors="replace").split("\n") if file.exists() else []:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            found.append(entry)
    return found


def everything(home):
    """Return the numbers of every request, oldest first: the saved ones, and those that still have their logs."""
    found = {key(entry): entry for entry in saved(home)}
    for folder in (home / "threads").glob("*"):
        if folder.name.isdecimal() and folder.is_dir() and not folder.is_symlink():
            entry = read(folder)
            found[key(entry)] = entry
    return sorted(found.values(), key=lambda entry: (entry.get("started") or "", entry.get("id") or ""))


def keep(home, folders):
    """Add these requests to the stats file, and return once they are safely on disk.
    A request that is already there is skipped, in case an earlier clean-up stopped halfway."""
    file = home / FILE
    text = file.read_text(encoding="utf-8", errors="replace") if file.exists() else ""
    known = {key(entry) for entry in saved(home)}
    new = [entry for entry in map(read, folders) if key(entry) not in known]
    if new:
        with open(file, "a", encoding="utf-8") as handle:
            handle.write("\n" if text and not text.endswith("\n") else "")
            handle.write("".join(json.dumps(entry) + "\n" for entry in new))
            handle.flush()
            os.fsync(handle.fileno())
