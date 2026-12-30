"""Runs one question from start to finish, and always leaves the log complete."""
from . import loop, model, thread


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
        current = thread.Thread(home / "threads")
        started(current.id)
        mob = loop.Mob(current, home / "reports", start_then_ask(), show)
        try:
            with mob.model:
                return job(mob), mob
        except (KeyboardInterrupt, HangUp):
            current.log("code", "finished", result="stopped by user", calls=mob.calls, tokens=mob.tokens)
            raise
        except model.ModelError:
            current.log("code", "finished", result="model error", calls=mob.calls, tokens=mob.tokens)
            raise
