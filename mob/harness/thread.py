"""The digital thread: one folder per request, holding everything that happened."""
import contextlib
import fcntl
import json
from datetime import datetime, timezone


class Busy(Exception):
    """Another request is running."""


@contextlib.contextmanager
def one_at_a_time(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".lock", "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy("I'm still working on another request. Try again in a moment.") from None
        yield


def last_number(folder):
    """The newest thread's number, or 0 if there are none."""
    if not folder.is_dir():
        return 0
    return max((int(item.name) for item in folder.iterdir() if item.name.isdecimal()), default=0)


class Thread:
    def __init__(self, folder, reports=None):
        self.reports = reports
        self.id = f"{last_number(folder) + 1:04d}"
        self.path = folder / self.id
        self.path.mkdir()

    def log(self, who, what, **details):
        """Append one step. The log is never rewritten."""
        line = {"time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "who": who, "what": what, **details}
        with open(self.path / "log.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")

    def save_facts(self, facts):
        (self.path / "facts.json").write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8")

    def save_report(self, text):
        """Write one new file in reports/ and return its name."""
        self.reports.mkdir(exist_ok=True)
        target = self.reports / f"{self.id}.md"
        with open(target, "x", encoding="utf-8") as handle:  # "x" refuses to overwrite.
            handle.write(text)
        return target.name

    def note(self, goal, decisions, next_step):
        """Rewrite the note: it says what is true now."""
        lines = [f"# {self.id}", "", f"**Goal:** {goal}", "", "**Decisions**", ""]
        lines += [f"- {item}" for item in decisions] + ["", f"**Next:** {next_step}", ""]
        (self.path / "note.md").write_text("\n".join(lines), encoding="utf-8")
