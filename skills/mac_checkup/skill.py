"""The Mac check-up skill: read-only numbers about this Mac. No model is used here."""
import re
import shutil
import subprocess
import time

TITLE = "Mac check-up"
CHECKS = ("disk", "memory", "uptime")
LABELS = {"disk": "Disk", "memory": "Memory", "uptime": "Time on"}
WORDS = {"disk": {"disk", "storage"}, "memory": {"memory", "ram"}}  # Words that belong to one check only.
ASKS = {"disk": "check the disk", "memory": "check the memory", "uptime": "check how long the Mac has been on"}
WHY = "that changes all the time"
NAMES = {**WORDS, "uptime": {"uptime"}}  # For a question that names a check.
ABOUT = ("my mac", "this mac", "the mac", "my computer")   # For "why is my Mac slow?", which names no check.
LOOK_FIRST = True   # Look before the model loads, or we would measure our own memory use.

# Wording for the Navigator.
MENU = """looks at this Mac and reports. It can look at disk (storage space), memory, and uptime
  (how long it has been on). It cannot change, delete, restart, or install anything."""
HINT = "A general question about the Mac needs all three."
TOPICS = "disk, memory, or uptime"
OFFER = "check this Mac's disk, memory, and uptime"
# Wording for the Scout and the Critic.
SUBJECTS = """disk space, memory,
  or how long the Mac has been on"""
SOURCE = "the user's Mac"


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, timeout=10, check=True).stdout


def disk():
    space = shutil.disk_usage("/System/Volumes/Data")
    percent = round(100 * space.free / space.total)
    return {"reading": f"{space.free / 1e9:.0f} GB free of {space.total / 1e9:.0f} GB ({percent}% free)",
            "status": "problem" if percent < 10 else "watch" if percent < 20 else "ok", "free": space.free, "total": space.total}


def memory():
    total = int(run("/usr/sbin/sysctl", "-n", "hw.memsize")) / 2**30
    free = re.search(r"free percentage: (\d+)%", run("/usr/bin/memory_pressure", "-Q")).group(1)
    level = run("/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level").strip()
    return {"reading": f"{free}% free of {total:.0f} GB",
            "status": {"1": "ok", "2": "watch"}.get(level, "problem")}


def uptime():
    started = int(re.search(r"sec = (\d+)", run("/usr/sbin/sysctl", "-n", "kern.boottime")).group(1))
    hours = int(time.time() - started) // 3600
    days, rest = divmod(hours, 24)
    parts = [f"{count} {word}{'' if count == 1 else 's'}" for count, word in ((days, "day"), (rest, "hour")) if count]
    return {"reading": f"on for {' and '.join(parts) or 'less than an hour'}",
            "status": "watch" if hours >= 30 * 24 else "ok"}


def look():
    """Return {check: {reading, status}}. A check that fails says so instead of guessing."""
    facts = {}
    for name, check in (("disk", disk), ("memory", memory), ("uptime", uptime)):
        try:
            facts[name] = check()
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            facts[name] = {"reading": "could not be read", "status": "unknown"}
    return facts
