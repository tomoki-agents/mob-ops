"""For "will 2 TB fit?". Code compares the two sizes, so no model does the math. Only for a plain question with one size.
Anything more complicated returns None, and goes to the Scout and the Critic."""
import re

from .checks import numbers

UNITS = {"m": 1e6, "g": 1e9, "t": 1e12}
SIZE = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)\s*(tb|gb|mb|(?:tera|giga|mega)bytes?|gigs?|teras?|megs?)\b(?!/)", re.IGNORECASE)
FITS = re.compile(r"\b(?:fits?|hold|room for|space for|enough (?:\w+ )?(?:space|room))\b", re.IGNORECASE)
# These change the math, or turn the question around.
TRICKY = re.compile(r"\b(?:if|after|before|once|when|until|each|every|per|times|twice|double|half|both|several|couple|few|many|much|long|"
                    r"not|other|delet\w+|remov\w+|free up|clean\w*|clear\w*|compress\w*|convert\w*|copies|daily|weekly|monthly|"
                    r"days?|weeks?|months?|years?|raid)\b|n['\u2019]t\b", re.IGNORECASE)
INSIDE = re.compile(r"\b(?:in|into|within|under|on|onto|from|to)\s+(?:an?\s+|the\s+|my\s+)?\Z", re.IGNORECASE)    # "fit in 500 GB"
A_DRIVE = re.compile(r"[\s-]*(?:\w+\s+)?(?:drives?|disks?|ssds?|hdds?|cards?|sticks?|volumes?|partitions?)\b", re.IGNORECASE)
TIGHT = 10      # percent; less than this left is worth a warning


def sizes(text):
    """Every size in the text, as (bytes, start, end)."""
    return [(float(found.group(1).replace(",", "")) * UNITS[found.group(2)[0].lower()], found.start(), found.end())
            for found in SIZE.finditer(text)]


def wanted(said, request, chat):
    """The one size that should fit, or None. `said` is what the user typed, and `request` is how the model spelled it out.
    The model may only repeat a size that is in the chat."""
    text = said if sizes(said) else request
    found = sizes(text)
    if len(found) != 1 or not (FITS.search(said) or FITS.search(request)) or TRICKY.search(said) or TRICKY.search(text):
        return None
    size, start, end = found[0]
    if numbers(f"{text[:start]} {text[end:]}") or INSIDE.search(text[:start]) or A_DRIVE.match(text[end:]):
        return None
    return size if size > 0 and size in [known for known, _, _ in sizes(chat)] else None


def amount(size):
    for unit, name in ((1e12, "TB"), (1e9, "GB")):
        if size >= unit:
            digits = f"{size / unit:.1f}"
            return f"{digits[:-2] if digits.endswith('.0') else digits if name == 'TB' else round(size / unit)} {name}"
    return f"{size / 1e6:.0f} MB"


def answer(said, request, chat, facts, skill):
    """One line that says if it fits, or None if this is not such a question."""
    places = [name for name, fact in facts.items() if "free" in fact]
    size = wanted(said, request, chat)
    if len(places) != 1 or not size:
        return None
    place, fact = places[0], facts[places[0]]
    about = set(re.findall(r"[a-z]+", f"{said} {request}".lower()))
    if any(about & names for check, names in skill.NAMES.items() if check != place):    # "Will it fit in memory?"
        return None
    free, total = fact["free"], fact["total"]
    if size > free:
        return f"{skill.LABELS[place]}: No, {amount(size)} doesn't fit. Only {amount(free)} is free of {amount(total)}, " \
               f"so you'd need about {amount(size - free)} more."
    left = free - size
    percent = round(100 * left / total)
    verdict = "Yes, but only just." if percent < TIGHT else f"Yes, {amount(size)} fits."
    return f"{skill.LABELS[place]}: {verdict} That would leave about {amount(left)} free of {amount(total)} ({percent}% free)."
