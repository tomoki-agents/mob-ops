"""Runs one question from start to finish, and always leaves the log complete."""
from pathlib import Path

from ..orchestration import loop
from . import approved, model, thread

ROLES = Path(__file__).resolve().parent.parent.parent / "roles"


def role(name):
    """The instructions of one role."""
    return (ROLES / f"{name}.md").read_text(encoding="utf-8")


def mob(record, ask, show=lambda who, text: None, skills=None):
    """Plug the real things into the loop."""
    return loop.Mob(record, ask, role, skills or approved.skills(), show)


class HangUp(BaseException):
    """The window was closed, or the program was told to stop."""


class start_then_ask:
    """Starts the model server on the first question, and stops it at the end."""

    def __enter__(self):
        self.server = None
        return self

    def __call__(self, prompt, form):
        if self.server is None:
            server = model.server()
            server.__enter__()
            self.server = server
        return model.ask(prompt, form)

    def __exit__(self, *error):
        if self.server is not None:
            self.server.__exit__(None, None, None)


def run(home, question, show, started=lambda number: None, note=""):
    """Return (message, mob). Raises Busy or ModelError with a message for the user."""
    return work(home, lambda mob: mob.run(question, note), show, started)


def work(home, job, show, started):
    """Give a job one thread and one mob, with the model server running. Returns (job's result, mob)."""
    with thread.one_at_a_time(home / "threads"):
        current = thread.Thread(home / "threads", home / "reports")
        started(current.id)
        team = mob(current, start_then_ask(), show)
        try:
            with team.model:
                return job(team), team
        except (KeyboardInterrupt, HangUp):
            current.log("code", "finished", result="stopped by user", calls=team.calls, tokens=team.tokens)
            raise
        except model.ModelError:
            current.log("code", "finished", result="model error", calls=team.calls, tokens=team.tokens)
            raise
