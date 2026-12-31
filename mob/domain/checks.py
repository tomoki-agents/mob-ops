"""Checks that need no judgment: invented numbers, false claims, and mixed-up readings."""
import re

COUNTED = "two three four five six seven eight nine ten eleven twelve".split()     # "one" is too common a word
ACTIONS = "deleted|removed|erased|moved|renamed|sent|emailed|installed|restarted|updated|scheduled|saved|changed|cleaned|" \
          "backed up|checked your|looked at your"
CLAIM = re.compile(rf"\bI(?:['\u2019]ve| have)?(?: just| already| now| successfully)? (?:{ACTIONS})\b"
                   rf"|\byour [\w ]{{1,40}} (?:has|have) been (?:{ACTIONS})\b", re.IGNORECASE)


def numbers(text):
    """Every number in the text, also when it is written as a word."""
    words = re.findall(r"[a-z]+", text.lower())
    return set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))) | \
        {str(value) for value, word in enumerate(COUNTED, 2) if word in words}


def claims_an_action(text):
    """In its own replies the Navigator has no tools, so "I deleted it" is never true."""
    return bool(CLAIM.search(text))


def honest(cannot, known):
    """The Critic never sees this line, so code replaces it if it has an invented number or a false claim."""
    made_up = numbers(cannot) - numbers(known) or claims_an_action(cannot)
    return "There's a part of this I can't do yet." if made_up else cannot


def check_draft(draft, facts, words):
    """Checks that need no judgment: every reading is covered, no number is invented,
    and no line is about the wrong thing."""
    problems = []
    if sorted(line["check"] for line in draft["lines"]) != sorted(facts):
        problems.append(f"write exactly one line for each of: {', '.join(facts)}")
    for line in draft["lines"]:
        extra = numbers(line["text"]) - numbers(facts.get(line["check"], {"reading": ""})["reading"])
        if extra:
            problems.append(f"{line['check']} uses a number that is not in its reading: {', '.join(sorted(extra))}")
        used = set(re.findall(r"[a-z]+", line["text"].lower()))
        for other, names in words.items():
            if other != line["check"] and used & names:
                problems.append(f"the {line['check']} line talks about {other}")
    extra = numbers(draft["headline"]) - numbers(" ".join(fact["reading"] for fact in facts.values()))
    if extra:
        problems.append(f"the headline uses a number that is not in the readings: {', '.join(sorted(extra))}")
    return problems
