"""Shows how the mob is doing: totals, and the few worst requests. Plain code that only reads; no model."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import stats

WORST = 3
RUNNING = timedelta(minutes=10)     # an unfinished request newer than this may still be running
STOPPED = {"blocked": "an agent stepped outside its job", "stopped": "it stopped itself",
           "model error": "the model didn't answer", "unfinished": "it never finished"}
RETRIED = {"numbers only": "it couldn't write a summary it trusted",
           "outline only": "it couldn't write a summary it trusted", "handed off, plain": "the handoff summary failed"}
NAMES = {"checked": "Checked answers", "answered": "Answered from memory",
         "no recipe": "Not something it can do", "needs a plan": "Plans for big jobs", "saved": "Drafts saved", "waiting for a yes": "Asked before saving", "stopped by user": "Stopped by you",
         "handed off": "Moved to a fresh session", "blocked": "Blocked", "stopped": "Stopped itself",
         "model error": "Model didn't answer", "unfinished": "Never finished", "numbers only": "Plain numbers only",
         "outline only": "Plain headings only", "handed off, plain": "Moved, without a summary"}


def when(entry):
    """The start time, or None if the log was too broken to say."""
    try:
        return datetime.strptime(entry["started"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (KeyError, TypeError, ValueError):
        return None


def day(entry):
    started = when(entry)
    return f"{started.astimezone():%b} {started.astimezone().day}" if started else "no date"


def finished(entry, now):
    started = when(entry)
    return entry["result"] != "unfinished" or not started or now - started > RUNNING


def rank(entry):
    """Worst first: it stopped, then it needed another try, then it used the most tokens."""
    result = entry["result"]
    return 0 if result in STOPPED else 1 if entry["refused"] or result in RETRIED else 2, -entry["tokens"]


def reason(entry):
    result = entry["result"]
    if result in STOPPED or result in RETRIED:
        return STOPPED.get(result) or RETRIED[result]
    if entry["refused"]:
        return "a draft was refused, so it tried again"
    return "nothing went wrong, it just used the most tokens"


def report(home, now=None):
    now = now or datetime.now(timezone.utc)
    entries = [entry for entry in stats.everything(home) if finished(entry, now)]
    if not entries:
        return "There are no past requests to look at yet."
    results = Counter(entry["result"] for entry in entries)
    tokens = sum(entry["tokens"] for entry in entries)
    lines = [f"{len(entries)} {'request' if len(entries) == 1 else 'requests'} since {day(entries[0])}", ""]
    lines += [f"- {NAMES.get(result, result)}: {count}" for result, count in results.most_common()]
    lines += ["", f"Tokens: {tokens:,} in all"]
    answers = results["checked"] + results["answered"]
    if answers:
        # Everything counts, also the requests that led nowhere, so waste shows up here.
        lines[-1] += f", or {round(tokens / answers):,} for each answer"
    lines += ["", "Worst first:"]
    lines += [f"- {entry['id']}, {day(entry)}: {reason(entry)} ({entry['tokens']:,} tokens)"
              for entry in sorted(entries, key=rank)[:WORST]]
    return "\n".join(lines)
