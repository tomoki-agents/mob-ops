"""The merge-request skill: reads what this branch changed. It only looks at git; it can't commit, push, or open anything."""
import subprocess
from pathlib import Path

from . import writer as WRITER  # noqa: F401  The engine uses this in place of the BLUF layout.

ROOT = Path(__file__).resolve().parent.parent.parent
MAIN = "main"
MOST = 12_000       # characters of changes; the rest is cut, so it fits in the model's memory

TITLE = "Merge request"
CHECKS = ("branch",)
LOOK_FIRST = False
ASKS = {"branch": "read this branch"}
WHY = "the draft must match what changed"

# Wording for the Navigator.
MENU = """drafts a merge request (MR or PR) for the current git branch, and checks its commit messages.
  It cannot commit, push, or open anything."""
HINT = ""           # there is only one check, so there is nothing to choose
TOPICS = "writing a merge request or checking commit messages"
OFFER = "draft a merge request for this branch"


def git(*command):
    try:
        return subprocess.run(["git", "--no-pager", *command], cwd=ROOT, capture_output=True, text=True, errors="replace",
                              timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        raise OSError("git couldn't tell me about this branch") from None


def read(name):
    """Return the commits and changes on this branch, compared with main."""
    if name not in CHECKS:
        raise KeyError(name)
    commits = git("log", "--no-merges", "--reverse", "--format=%s%n%b", f"{MAIN}..HEAD")
    if not commits:
        raise OSError("this branch has no commits that main doesn't have")
    subjects = git("log", "--no-merges", "--reverse", "--format=- %s", f"{MAIN}..HEAD")
    # No outside tools: git can be set up to run other programs to show a change.
    changes = git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--unified=1", f"{MAIN}...HEAD")
    if len(changes) > MOST:
        changes = changes[:MOST] + "\n(the rest is cut off)"
    files = git("diff", "--no-ext-diff", "--no-textconv", "--stat=100", f"{MAIN}...HEAD")
    return f"{WRITER.SUBJECTS}\n{subjects}\n\nCommit messages in full:\n{commits}\n\nFiles:\n{files}\n\nChanges:\n{changes}"
