"""The plugs: what the mob needs from the outside. The harness provides the real ones, and tests use stand-ins."""
from typing import Any, Callable, Protocol, Tuple, runtime_checkable

# Ask a model: (prompt, form) in, (reply text, tokens in, tokens out) back.
AskModel = Callable[[str, dict], Tuple[str, int, int]]
# Get the instructions of a role, by its name.
ReadRole = Callable[[str], str]
# Tell the user how it is going: (who, text).
Show = Callable[[str, str], None]


@runtime_checkable
class Record(Protocol):
    """Where one request is written down. It can add, but never change or delete what is there."""
    id: str

    def log(self, who: str, what: str, **details: Any) -> None: ...
    def save_facts(self, facts: dict) -> None: ...
    def note(self, goal: str, decisions: list, next_step: str) -> None: ...
    def save_report(self, text: str) -> str: ...


@runtime_checkable
class Files(Protocol):
    """The one folder for changes. It can say what is there and make a new file. There is no edit and no delete."""

    def look(self, name: str) -> dict: ...
    def write(self, name: str, text: str) -> str: ...


@runtime_checkable
class Skill(Protocol):
    """What every skill brings. It also has one of these: look(), to take readings; read(name), to open
    a page; or search(request) with open_file(name), to find files."""
    TITLE: str
    CHECKS: Tuple[str, ...]
    MENU: str
    HINT: str
    TOPICS: str
    OFFER: str
    LOOK_FIRST: bool
    ASKS: dict      # what the Scout is asked to do, for each check
    WHY: str        # why the Navigator can't know it by itself
