"""Is this a big job? Code decides, from the user's own words, before any model is called. Big jobs get a plan first.
It can only make a job bigger, never smaller."""
import re
from typing import List, NamedTuple

FLAGS = re.IGNORECASE
RISKY = "delete|erase|wipe|format|install|uninstall|restart|reboot|shut down|deploy|roll back"   # always a change
GENTLE = "move|rename|edit|update|change|fix|remove|clean up|clean|configure|set up|upgrade|back up|replace|organi[sz]e"
WRITING = "write|draft|create|make|build|design|prepare|put together|plan"
TELLING = "explain|describe|teach me|tell me|walk me through|give me|show me"
READING = "read|summari[sz]e|review|compare|check|go through|look through|explain|audit"
# A gentle verb counts only with one of these, so "fix this sentence" stays a normal question.
THINGS = re.compile(r"\b(?:files?|folders?|director(?:y|ies)|disks?|drives?|nas|mac|computer|servers?|homelab|network|router|"
                    r"firewall|docker|containers?|config\w*|settings?|backups?|passwords?|keys?|cameras?|apps?|macos|software|"
                    r"packages?|scripts?|playbooks?|pipelines?|repos?|downloads|desktop|photos|receipts?|\S+\.[a-z]{2,4})\b", FLAGS)
LONG = re.compile(r"\b(?:plans?|guides?|essays?|reports?|manuals?|runbooks?|documentation|documents?|proposals?|polic(?:y|ies)|"
                  r"strateg(?:y|ies)|playbooks?|handbooks?)\b", FLAGS)
DEEP = re.compile(r"\b(?:in depth|in-depth|in full|full detail|great detail|deep dive|everything (?:about|there is)|"
                  r"from start to finish|(?:full|complete|comprehensive) (?:explanation|overview|guide|breakdown))\b", FLAGS)
MANY = re.compile(r"\b(?:all|every|each)\b(?: \w+){0,3} (?:files?|documents?|docs|pages?|folders?|repos?|receipts?)\b", FLAGS)
CRITICAL = {"backups": r"back(?:ing)?[ -]?ups?", "the firewall": "firewall", "passwords or keys": r"passwords?|ssh|secrets?|"
            r"(?:api|private|encryption) keys?", "money": r"money|bank\w*|tax(?:es)?|receipts?|invoices?|payments?",
            "Docker": r"docker|containers?", "the router": "router"}
# An order starts a sentence, or follows words like "please" and "can you". "How do I delete a file?" is not an order.
ASKED = r"(?:please|can you|could you|will you|would you|i want you to|i need you to|i'd like you to|help me|let's|go ahead and)"
SOFT = r"(?:(?:please|just|also|now|then|first|quickly|to|me|and|hey|ok|okay)[ ,]+)*"
QUESTION = re.compile(r"\s*(?:how|what|what's|why|which|who|where|when|should|is|are|am|do|does|did|was|can i|could i)\b", FLAGS)
JUST_ANSWER = re.compile(r"^\W*just answer\b(?: (?:it|this|me))?[\s:,.!-]*|[\s:,.!-]*\bjust answer\b(?: (?:it|this|me))?\W*$", FLAGS)
CHANGES, WISH = "it changes something", "you asked for a plan"
PLAN = re.compile(r"\s*/plan\b\s*", FLAGS)


class Size(NamedTuple):
    reasons: List[str]      # why it is big; empty for a small job
    firm: bool              # True if "just answer" can't skip the plan


def orders(text, verbs):
    """The sentences that tell the mob to do one of these things."""
    found = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", text):
        start = rf"(?:, (?:and|then)|\b{ASKED})" if QUESTION.match(sentence) else rf"(?:^|,|\band\b|\bthen\b|\b{ASKED})"
        if re.search(rf"{start}\s*{SOFT}(?:{verbs})\b(?! me\b(?! an?\b))", sentence, FLAGS):
            found.append(sentence)
    return found


def size(request):
    """Judge the user's words. Naming something critical is not enough: "what is a backup?" is a small question."""
    text = request.replace("\u2019", "'").strip()
    changes = orders(text, RISKY) + [line for line in orders(text, GENTLE) if THINGS.search(line)]
    writes = [line for line in orders(text, WRITING) if LONG.search(line)]
    reads = [line for line in orders(text, READING) if MANY.search(line)]
    long = [line for line in orders(text, f"{TELLING}|{WRITING}") if DEEP.search(line)]
    reasons = [why for why, found in ((CHANGES, changes), ("it writes something long", writes),
                                      ("it covers many files", reads), ("it needs a long explanation", long)) if found]
    touched = " ".join(changes + writes)
    critical = [name for name, words in CRITICAL.items() if re.search(rf"\b(?:{words})\b", touched, FLAGS)]
    if critical:
        reasons.append(f"it touches {' and '.join(critical)}")
    return Size(reasons, bool(changes or critical))


def wished(request):
    """What the user typed on top: (the request itself, "plan", "answer", or nothing)."""
    if PLAN.match(request):
        return PLAN.sub("", request, count=1), "plan"
    if JUST_ANSWER.search(request):
        return JUST_ANSWER.sub("", request).strip(), "answer"
    return request, ""


def judge(request, wish=""):
    """The reasons to stop for a plan. "Just answer" skips it, but never for a change or something critical."""
    found = size(request)
    if wish == "plan":
        return found._replace(reasons=found.reasons or [WISH])
    return found if found.firm or wish != "answer" else Size([], False)


def message(found):
    *most, last = found.reasons
    why = "You asked for a plan first." if found.reasons == [WISH] else \
        f"This is a big job: {', '.join(most) + ', and ' if most else ''}{last}.\nWe should agree on a plan first."
    cannot = "make plans or change things" if CHANGES in found.reasons else "make plans"
    text = f"{why} I can't {cannot} yet, so I haven't started anything."
    return text if found.firm else f"{text}\n\nFor a quick answer without a plan, say: just answer"
