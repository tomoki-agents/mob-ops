"""For the Navigator's own replies: it answers from what the model learned in training. Nothing can check that,
so code always says so."""
import re
from datetime import datetime

ANSWER = {"type": "string", "maxLength": 2000}
FORM = {"type": "object", "additionalProperties": False, "required": ["next", "answer"], "properties": {
    "next": {"type": "string", "enum": ["answer", "cannot"]}, "answer": ANSWER}}
NOT_CHECKED = "(From memory, not checked.)"
NOTHING_DONE = "(To be clear: nothing was done. I can only look, not change or send anything.)"
ACTIONS = "deleted|removed|erased|moved|renamed|sent|emailed|installed|restarted|updated|scheduled|saved|changed|cleaned|" \
          "backed up|checked your|looked at your"
CLAIM = re.compile(rf"\bI(?:['\u2019]ve| have)?(?: just| already| now| successfully)? (?:{ACTIONS})\b"
                   rf"|\byour [\w ]{{1,40}} (?:has|have) been (?:{ACTIONS})\b", re.IGNORECASE)
REMEMBERED = 300    # characters of the answer kept for follow-ups

STYLE = """For "cannot", one or two short, friendly sentences on what you can't do and,
  if it helps, what the user could do instead. Never say that something was done.
  For "answer", the reply itself, in plain words and only as long as it needs to be. If you are not sure, say so.
  Never make up a source, a quote, or something about the user. Never put a double quote mark inside the answer,
  because it would end the answer there. Use single ones, also in code. Only when the user asks you to explain
  something, start with one or two sentences that give the main point, then an empty line, "Short version:", and 2 to 5
  lines that start with "- "."""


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


def given(before, request, now=None):
    return f"Today is {now or datetime.now():%A, %B %d, %Y}.\n\n{before}The user's request:\n{request}"


def clean(text):
    """Drop control characters, so the answer can't move the cursor or hide text."""
    return "".join(letter if letter.isprintable() or letter == "\n" else " " for letter in text).strip()


def claims_an_action(text):
    """In its own replies the Navigator has no tools, so "I deleted it" is never true."""
    return bool(CLAIM.search(text))


def short(text):
    """One line for the chat note, so it stays small."""
    line = " ".join(text.split())
    return line if len(line) <= REMEMBERED else line[:REMEMBERED].rsplit(" ", 1)[0] + "..."
