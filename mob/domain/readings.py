"""For skills that take readings: what the Scout writes, and what the Critic checks."""
from .forms import SHORT, form

CRITIC_FORM = form(
    verdicts={"type": "array", "items": form(
        line={"type": "integer"}, supported={"type": "boolean"}, reason=SHORT)})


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
