"""For skills that take readings: what the Scout writes, and what the Critic checks."""
import re

from .forms import SHORT, form

CRITIC_FORM = form(
    verdicts={"type": "array", "items": form(
        line={"type": "integer"}, supported={"type": "boolean"}, reason=SHORT)})


# Questions that need thinking, not only the numbers. When in doubt, a word belongs here.
THINK = re.compile(r"\b(?:why|how come|explain|describe|tell me about|mean|means|meaning|cause[sd]?|because|reason|should|"
                   r"recommend|advice|suggest|need|enough|too|fit|fits|room|space for|a lot|if|will|would|when|until|run out|"
                   r"running out|slow\w*|fast\w*|better|worse|than|compare[ds]?|versus|vs|changed?|trend|usual\w*|"
                   r"yesterday|last (?:week|month|time)|before)\b|\d", re.IGNORECASE)
MOODS = (("problem", "Needs attention"), ("unknown", "Could not be read"), ("watch", "Worth watching"))


def only_facts(*texts):
    """True if the readings answer this by themselves, so code can reply without the Scout and the Critic."""
    return not any(THINK.search(text) for text in texts)


def plain(facts, labels):
    """The answer in fixed words. Code copies the numbers and the status, so there is nothing to check."""
    if len(facts) == 1:
        (name, fact), = facts.items()
        if fact["status"] == "unknown":     # The reading says what went wrong.
            return [f"{labels[name]}: {fact['reading'][:1].upper()}{fact['reading'][1:]}."]
        reading = f"{fact['reading']}. "
        return [f"{labels[name]}: {reading}{dict(MOODS).get(fact['status'], 'Looks fine')}."]
    found = []
    for status, mood in MOODS:
        names = [labels[name] for name, fact in facts.items() if fact["status"] == status]
        found += [f"{mood}: {', '.join(names)}."] if names else []
    return [" ".join(found) or "Everything looks fine.", ""] + \
        [f"- {labels[name]}: {fact['reading']}" for name, fact in facts.items()]


def in_short(facts):
    """How it went, without the numbers."""
    found = {fact["status"] for fact in facts.values()}
    return next((f"{mood}." for status, mood in MOODS if status in found), "Looks fine.")


def scout_form(skill):
    return form(
        headline=SHORT,
        lines={"type": "array", "items": form(
            check={"type": "string", "enum": list(skill.CHECKS)}, text=SHORT)},
        missing=SHORT)


def scout_task(skill):
    return f"""Your task: explain these readings to the user in plain words.

Rules:
- Use only the readings below. Copy numbers exactly as written. Add no other numbers.
- status is already decided: ok, watch, problem, or unknown. Your words must match it.
- Do not give causes, advice, or predictions.

Form:
- headline: one short sentence that answers the user's question.
- lines: for each reading, one full sentence that names what it is about, such as {skill.SUBJECTS}.
- missing: anything you needed but were not given. Otherwise an empty string."""


def critic_task(skill):
    return f"""Your task: compare a draft with the readings. You did not write the draft. Look for mistakes.
The readings come from {skill.SOURCE}. Judge each line on its own, even if another line is wrong.

For every numbered line, decide:
- supported: true only if the readings back up everything the line says.
- reason: if not supported, what is wrong, in a few words. Otherwise an empty string.
A line is not supported if it has a wrong number, a cause, advice, or a mood that does not match the status."""
