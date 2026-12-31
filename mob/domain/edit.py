"""Is this a change to the finished draft? Code decides, from the user's words and whether the draft was the last thing
they talked about. And it checks the parts of a change that can be counted."""
import re

from .size import CHANGES, LONG, size

VERBS = r"make|shorten|rewrite|rephrase|reword|add|remove|change|fix|simplify|expand|translate|leave out|include|use|cut|replace|" \
        r"turn|mention|drop|put|start|end|explain more|keep|split|merge|swap|update|edit|delete|take out|give"
START = re.compile(rf"\s*(?:(?:please|ok|okay|now|great|thanks|nice|and|also|but|then|can you|could you|just)[\s,.!]+)*(?:{VERBS})\b",
                   re.IGNORECASE)
BARE = re.compile(r"\s*(?:a (?:bit|little) )?(?:shorter|longer|simpler|clearer|friendlier|less formal|more \w+)(?: please)?[\s.!]*", re.IGNORECASE)
DRAFT = re.compile(r"\b(?:the|this|that|my) (?:\w+ )?(?:draft|guide|essay|report|text|runbook|summary)\b", re.IGNORECASE)
PART = re.compile(r"\b(?:it|draft|parts?|sections?|sentences?|paragraphs?|titles?|headings?|steps?|intro|introduction|ending|tone|words?|"
                  r"bullets?|examples?)\b", re.IGNORECASE)
NEW = re.compile(r"\b(?:make|give)(?: me)? an? \b", re.IGNORECASE)
SHORTER = re.compile(r"\b(?:shorter|shorten|cut it down|more concise|briefer|trim)\b", re.IGNORECASE)


def wanted(reply, fresh):
    """True if this asks to change the draft. `fresh` is True while the draft was the last thing talked about.
    Something that would change the Mac is never an edit, unless it is about a part of the text."""
    if BARE.fullmatch(reply):
        return fresh
    if not START.match(reply) or (NEW.search(reply) and LONG.search(reply)):
        return False
    if DRAFT.search(reply):
        return True
    return fresh and (bool(PART.search(reply)) or CHANGES not in size(reply).reasons)


WHOLE = re.compile(r"\b(?:rewrite|rephrase|reword|translate|simplify|simpler|clearer|friendlier|formal|tone|style|beginners?|kids?|"
                   r"child(?:ren)?|year[ -]olds?|audience|in (?:plain|simple) (?:words|english))\b", re.IGNORECASE)


ONE_PART = re.compile(r"\b(?:part|section|sentence|paragraph|title|heading|step|intro\w*|ending)\b", re.IGNORECASE)


def whole(change):
    """True if every sentence should change, such as for a new tone."""
    return bool(WHOLE.search(change)) and not ONE_PART.search(change)


def order(change):
    """What the Driver is told. Unless it is about the whole text, the rest should stay as it is."""
    if whole(change):
        return f"Rewrite every sentence of the draft so far, as the user asked: {change}. Keep the facts, the names, and the paragraphs."
    return f"Change the draft so far: {change}. Keep everything else as it is."


def check(change, before, after):
    """Checks on the new version that need no judgment."""
    if after.split() == before.split():
        return ["nothing changed: make the change the user asked for"]
    if whole(change) and " ".join(before.split()) in " ".join(after.split()):
        return ["the old draft is still in there: give only the new version, once"]
    count, was = len(after.split()), len(before.split())
    if SHORTER.search(change) and count >= was:
        return [f"it must get shorter: it was {was} words, and now it is {count}"]
    return []
