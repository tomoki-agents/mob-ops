"""The safety gate. Every change goes through it, twice: before the user is asked, and again right after the yes.
Plain code, no model. It decides from facts that the harness brings, so no agent can talk its way past it."""
import re

from . import draft

LONGEST = 20_000    # characters
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,59}\.(?:md|txt)")
SMALL = set("a an the and or of on in to for with how your my our their is are it that this short full complete detailed "
            "comprehensive concise clear new".split())
# "save it", "please save the guide as cats.md". Nothing else counts as asking for a save.
SAVE = re.compile(r"(?:(?:please|ok|okay|yes|great|thanks|now|can you|could you)[\s,.!]+)*save (?:it|this|that|(?:the|this|that|my) "
                  r"(?:draft|guide|plan|essay|report|text|file|runbook|document|summary))(?: (?:as|to|called|named|in) (?P<name>.+?))?"
                  r"(?:[\s,]+please)?[\s.!?]*", re.IGNORECASE)
YES, NO = {"yes", "y", "yes please", "yes save it"}, {"no", "n", "no thanks", "don't", "do not", "not yet", "cancel", "stop"}


def asked_to_save(text):
    """Return the name the user gave, an empty string if they gave none, or None if this is not about saving."""
    found = SAVE.fullmatch(text.strip())
    return found and (found.group("name") or "").strip(" '\"`")


def name_for(goal):
    """A short file name from the goal of the plan."""
    words = [word for word in re.findall(r"[a-z0-9]+", goal.lower()) if word not in SMALL]
    return ("-".join(words[:5])[:50].strip("-") or "draft") + ".md"


def tidy(name):
    """The user may type "Cat names". A path stays a path, so the gate can refuse it."""
    if re.search(r"[/\\~]|\.\.", name):
        return name
    base, dot, end = name.lower().rpartition(".")
    base, end = (base, end) if dot and re.fullmatch(r"[a-z0-9]{1,5}", end) else (name.lower(), "md")
    return f"{re.sub(r'[^a-z0-9]+', '-', base).strip('-')}.{end}"


def problems(name, text, facts):
    """Every reason not to save. Facts: inside (the folder is really the approved one), exists, and public (in a git repo)."""
    found = []
    if not NAME.fullmatch(name):
        found.append("the name must be one plain word or more, ending in .md or .txt, without a folder")
    if not facts["inside"]:
        found.append("it would land outside the one approved folder")
    if facts["public"]:
        found.append("that folder is part of a git repo, so a private draft could end up on GitHub")
    if facts["exists"]:
        found.append("a file with that name is already there, and I never overwrite")
    if not text.strip():
        found.append("the draft is empty")
    if len(text) > LONGEST:
        found.append("the draft is too long")
    if draft.SECRET.search(text):
        found.append("it has something that looks like a password or key")
    if draft.BANNED.search(text):
        found.append("it has a dangerous command")
    return found


def refusal(reasons):
    return "I didn't save it:\n" + "\n".join(f"- {reason}" for reason in reasons) + \
        "\nThe draft is still here. To use another name, say: save it as another-name"


def question(place, text, new_folder, serious=()):
    """What the user agrees to: the exact file, how big it is, what the Critic still sees, and how to undo it."""
    count, gaps = len(text.splitlines()), text.lower().count("[fill in")
    lines = ["I'd save the draft as one new file:", f"  {place}  ({count} line{'' if count == 1 else 's'})"]
    if new_folder:
        lines.append("The folder is new, so I'd make that too.")
    if gaps:
        lines.append(f"It still has {gaps} place{'' if gaps == 1 else 's'} for you to fill in.")
    if serious:
        lines += ["The Critic still sees a serious problem in it:"] + [f"- {problem}" for problem in serious]
    return "\n".join(lines + ["Nothing gets overwritten. To undo it, delete that file.", "Save it? yes or no"])
