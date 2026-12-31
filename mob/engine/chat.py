"""For questions that no skill fits: the model answers from what it learned in training. Nothing can check that,
so code always says so."""
from datetime import datetime

FORM = {"type": "object", "additionalProperties": False, "required": ["kind", "answer"], "properties": {
    "kind": {"type": "string", "enum": ["answer", "cannot"]}, "answer": {"type": "string", "maxLength": 1500}}}
NOT_CHECKED = "(From memory, not checked.)"
REMEMBERED = 300    # characters of the answer kept for follow-ups


def task(skills):
    offers = "\n".join(f"- {skill.OFFER}" for skill in skills.values())
    return f"""Your task: reply to the user's request yourself. No recipe fits it.

You run on the user's Mac, without the internet. In this reply you have no tools: you cannot open files, look anything
up, see live information, or do anything on the Mac or elsewhere.

If the user asks what you can do, these also work when asked for directly:
{offers}

Form:
- kind: "answer" if you can help with words alone, such as facts, explanations, ideas, advice, writing, code, or small
  talk. "cannot" if it needs live information, such as weather, news, or prices, or needs something to be done or
  looked at.
- answer: for "answer", the reply itself, in plain words and under 120 words, unless the user asks for more. If you are
  not sure, say so. Never make up a source, a quote, or something about the user.
  For "cannot", one or two short, friendly sentences on what you can't do and, if it helps, what the user could do
  instead. Never say that something was done."""


def given(asked, now=None):
    return f"Today is {now or datetime.now():%A, %B %d, %Y}.\n\n{asked}"


def clean(text):
    """Drop control characters, so the answer can't move the cursor or hide text."""
    return "".join(letter if letter.isprintable() or letter == "\n" else " " for letter in text).strip()


def short(text):
    """One line for the chat note, so it stays small."""
    line = " ".join(text.split())
    return line if len(line) <= REMEMBERED else line[:REMEMBERED].rsplit(" ", 1)[0] + "..."
