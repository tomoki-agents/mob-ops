"""For the Navigator's own replies: it answers from what the model learned in training. Nothing can check that,
so code always says so."""
import re
from datetime import datetime

ANSWER = {"type": "string", "maxLength": 2000}
FORM = {"type": "object", "additionalProperties": False, "required": ["next", "answer"], "properties": {
    "next": {"type": "string", "enum": ["answer", "cannot"]}, "answer": ANSWER}}
NOT_CHECKED = "(From memory, not checked.)"
NOTHING_DONE = "(To be clear: nothing was done. I can only look, not change or send anything.)"
REMEMBERED = 300    # characters of the answer kept for follow-ups

STYLE = """For "cannot", one or two short, friendly sentences on what you can't do and,
  if it helps, what the user could do instead. Never say that something was done.
  For "answer", the reply itself, in plain words and only as long as it needs to be. If you are not sure, say so.
  Never make up a source, a quote, or something about the user. Never put a double quote mark inside the answer,
  because it would end the answer there. Use single ones, also in code. Only when the user asks you to explain
  something, start with one or two sentences that give the main point, then an empty line, "Short version:", and 2 to 5
  lines that start with "- "."""


# Code spots the word and puts this right after the request, because the model often forgets it in the long instructions.
EXPLAIN = re.compile(r"\bexplain\b", re.IGNORECASE)
LAYOUT = """(If you answer this yourself: one or two sentences with the main point, an empty line, "Short version:", then 2 to 5
lines that start with "- " and end with a period.)"""


def offers(skills):
    listed = "\n".join(f"- {skill.OFFER}" for skill in skills.values())
    return f"If the user asks what you can do, these also work when asked for directly:\n{listed}"


def task(skills):
    """For when a helper had nothing to offer after all."""
    return f"""Your task: reply to the user's request yourself. No helper has anything on it.

You run on the user's Mac, without the internet. In this reply you cannot open files, look anything up, or do anything.

{offers(skills)}

Form:
- next: "answer" if words alone can help. "cannot" if it needs live information, or something to be done or looked at.
- answer: {STYLE}"""


def given(before, request, now=None, layout=True):
    text = f"Today is {now or datetime.now():%A, %B %d, %Y}.\n\n{before}The user's request:\n{request}"
    return f"{text}\n\n{LAYOUT}" if layout and EXPLAIN.search(request) else text


def clean(text):
    """Drop control characters, so the answer can't move the cursor or hide text."""
    return "".join(letter if letter.isprintable() or letter == "\n" else " " for letter in text).strip()


def short(text):
    """One line for the chat note, so it stays small."""
    line = " ".join(text.split())
    return line if len(line) <= REMEMBERED else line[:REMEMBERED].rsplit(" ", 1)[0] + "..."
