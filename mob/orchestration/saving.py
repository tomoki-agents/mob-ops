"""Saves a finished draft: the gate checks, the user says yes, the gate checks again, the Driver saves. No model is called."""
from ..domain import gate
from ..ports import Files


def offer(files: Files, name, text):
    """Return (what to tell the user, True if they can say yes to it)."""
    try:
        facts = files.look(name)
    except OSError as exc:
        return gate.refusal([str(exc)]), False
    reasons = gate.problems(name, text, facts)
    return (gate.refusal(reasons), False) if reasons else (gate.question(facts["place"], text, facts["new_folder"]), True)


def save(mob, files: Files, name, text):
    """After the yes. Things may have changed since the question, so the gate looks again. Returns (message, result)."""
    try:
        facts = files.look(name)
        reasons = gate.problems(name, text, facts)
        mob.thread.log("code", "safety gate", file=name, problems=reasons)
        if reasons:
            return gate.refusal(reasons), "stopped"
        found = files.write(name, text)
        mob.thread.log("driver", "tool", tool="save_draft", file=facts["place"], same=found == text)
    except (OSError, ValueError) as exc:
        return gate.refusal([f"{exc}"]), "stopped"
    if found != text:
        return f"Something went wrong: {facts['place']} is there, but it is not the same as the draft. Please look at it.", "stopped"
    mob.memory = f"Asked: Save the draft. Answer: Saved as {facts['place']}."
    mob.show("DRIVER", f"saved {facts['place']}")
    return f"Saved: {facts['place']}\nI read it back, and it matches the draft. To undo it, delete that file.", "saved"
