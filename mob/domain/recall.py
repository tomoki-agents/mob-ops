"""Older parts of a chat that fit the user's question. Code finds them by their words, so it costs no model call.
Only the user's own words and the short memory lines are used, never full answers: those can hold text from files."""
import re

SAID, ANSWERED = 400, 300   # characters kept of each older request, and of its answer
MOST = 3                    # older requests in one note
FIRST, LAST = 5, 15         # requests in the overview, when no words match
WORD = re.compile(r"[a-z0-9]+")
COMMON = set("""a about after again all also am an and any are as ask asked at be because been before but by can could did do does
earlier for from get give go going good had has have he her here him his how i if in into is it its just know last let like
make me mention mentioned more most my need no not now of off ok on one or our out please remember said say she should so some
still talk talked tell than thanks that the their them then there these they thing things think this those to told too up us use
want was we were what when where which who why will with would yes you your call called""".split())
BACK = re.compile(r"\b(?:remember|remind me|earlier|(?:did|have|had) (?:i|we|you)\b|i (?:said|told|asked|mentioned|wanted|decided|planned)|"
                  r"we (?:said|talked|discussed|decided|agreed|planned)|you (?:said|told|suggested|recommended|gave)|first thing|so far)\b",
                  re.IGNORECASE)
OURS = re.compile(r"\b(?:my|our|mine|ours|i|we)\b", re.IGNORECASE)


def words(text):
    """The words that carry meaning, without common endings."""
    found = set(WORD.findall(text.lower())) - COMMON
    return {re.sub(r"(?:ing|ed|es|s)\Z", "", word) if len(word) > 4 else re.sub(r"(?<=[a-z]{3})s\Z", "", word) for word in found}


def requests(history):
    """The chat as (what the user said, what came of it), oldest first."""
    found = []
    for entry in history:
        if entry["who"] == "you":
            found.append([entry["text"], ""])
        elif entry["who"] == "memory" and found:
            found[-1][1] = entry["text"]
    return found


def older(history, recent):
    """The requests before the most recent ones, which are in the chat note anyway."""
    found = requests(history)
    known = [index for index, (_, memory) in enumerate(found) if memory]
    return found[:known[-recent]] if len(known) > recent else []


def cut(text, most):
    line = " ".join(text.split())
    return line if len(line) <= most else line[:most].rsplit(" ", 1)[0] + "..."


def line(said, memory):
    """One older request for the note. What a look found is left out, because readings change."""
    result = "" if "Looked at:" in memory else memory.split(" Answer: ", 1)[-1]
    return f"- Long before: The user said: {cut(said, SAID)}" + (f" Answer: {cut(result, ANSWERED)}" if result else "")


def find(question, past):
    """The lines about older requests that belong to this question, oldest first. Usually none."""
    asked, back = words(question), bool(BACK.search(question))
    if not past or not (asked or back):
        return []
    texts = [words(f"{said} {'' if 'Looked at:' in memory else memory}") for said, memory in past]
    rare = {word: 1 / sum(word in text for text in texts) for word in asked if any(word in text for text in texts)}
    needed = 1 if back or OURS.search(question) else 2      # A general question needs more than one word in common.
    scored = [(sum(rare[word] for word in asked & text), index) for index, text in enumerate(texts) if len(asked & text) >= needed]
    best = sorted(index for _, index in sorted(scored, reverse=True)[:MOST])
    if best:
        return [line(*past[index]) for index in best]
    return overview(past) if back else []


def overview(past):
    """What the user said, in short, for a question about the chat that shares no words with it."""
    chosen = past if len(past) <= FIRST + LAST else past[:FIRST] + past[-LAST:]
    return [f"- Long before: The user said: {cut(said, 90)}" for said, _ in chosen]
