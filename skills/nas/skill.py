"""The NAS skill: how much space is left on it. It never opens a file or a folder there. No model is used here."""
import os
import re
import shutil
import threading
from pathlib import Path

TITLE = "NAS"
CHECKS = ("nas",)
LABELS = {"nas": "NAS"}
WORDS = NAMES = {"nas": {"nas"}}
ASKS = {"nas": "check the NAS"}
WHY = "that changes all the time"
ABOUT = ("my nas", "the nas")
LOOK_FIRST = False  # Only when asked, because a sleeping NAS is slow to answer.
EVERY = 300         # seconds between looks for the homelab pane, so the NAS can sleep

# Wording for the Navigator.
MENU = """looks at the user's NAS (network storage) and reports its free space, and if it is connected to this Mac.
  It cannot see its files, speed, or health, and cannot change or restart anything."""
HINT = ""
TOPICS = "the space on the user's NAS or if it is connected"
OFFER = "check the space on the NAS"
# Wording for the Scout and the Critic.
SUBJECTS = "the space on the NAS"
SOURCE = "the user's NAS"

VOLUMES = Path("/Volumes")      # where macOS puts connected drives
NAME_FILE = Path(__file__).resolve().parent.parent.parent / "nas.txt"     # not in git, because the repo is public
WAIT = 5    # seconds; a NAS that is asleep or gone can keep a program waiting for minutes
asking = None   # the look that is still waiting for an answer


def name():
    """The NAS's name in Finder, or None. It can only be a drive, never a path."""
    try:
        text = NAME_FILE.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    return text if re.fullmatch(r"[^/\x00-\x1f.][^/\x00-\x1f]{0,79}", text) else None


def amount(size):
    return f"{size / 1e12:.1f} TB" if size >= 1e12 else f"{size / 1e9:.0f} GB"


def space(folder):
    if not os.path.ismount(folder):     # Without this, a leftover folder would show the Mac's own disk.
        return {"reading": "not connected to this Mac", "status": "unknown"}
    found = shutil.disk_usage(folder)
    percent = round(100 * found.free / found.total)
    return {"reading": f"{amount(found.free)} free of {amount(found.total)} ({percent}% free)",
            "status": "problem" if percent < 10 else "watch" if percent < 20 else "ok", "free": found.free, "total": found.total}


def look():
    """Return {check: {reading, status}}. It gives up after a few seconds, and never has two looks waiting."""
    global asking
    chosen, answer = name(), []
    if not chosen:
        return {"nas": {"reading": "not set up yet, put its Finder name in nas.txt", "status": "unknown"}}

    def ask():
        try:
            answer.append(space(VOLUMES / chosen))
        except (OSError, ValueError, ArithmeticError):
            answer.append({"reading": "could not be read", "status": "unknown"})
    if not (asking and asking.is_alive()):
        asking = threading.Thread(target=ask, daemon=True)
        asking.start()
        asking.join(WAIT)
    return {"nas": answer[0] if answer else {"reading": "did not answer in time", "status": "unknown"}}
