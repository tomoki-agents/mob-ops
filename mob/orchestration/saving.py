"""Saves a finished draft: the gate checks, the user says yes, the gate checks again, the Driver saves. No model is called."""
from ..domain import gate
from ..ports import Files


ASKING = "waiting for a yes"


def free_name(files: Files, name):
    """The user gave no name, so take the first free one: cats.md, then cats-2.md. The gate still checks it."""
    base, _, end = name.rpartition(".")
    for number in range(1, 100):
        found = name if number == 1 else f"{base}-{number}.{end}"
        try:
            if not files.look(found)["exists"]:
                return found
        except OSError:
            break
    return name


def offer(mob, files: Files, name, text, serious=()):
    """Before the question. Returns (what to tell the user, result). They can say yes only if the result is ASKING."""
    try:
        facts = files.look(name)
        reasons = gate.problems(name, text, facts)
    except OSError as exc:
        reasons = [str(exc)]
    mob.thread.log("code", "safety gate", file=name, problems=reasons)
    if reasons:
        return gate.refusal(reasons), "stopped"
    return gate.question(facts["place"], text, facts["new_folder"], serious), ASKING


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
        mob.thread.log("code", "safety gate", file=name, problems=[str(exc)])
        return gate.refusal([str(exc)]), "stopped"
    if found != text:
        return f"Something went wrong: {facts['place']} is there, but it is not the same as the draft. Please look at it.", "stopped"
    mob.memory = f"Asked: Save the draft. Answer: Saved as {facts['place']}."
    mob.show("DRIVER", f"saved {facts['place']}")
    return f"Saved: {facts['place']}\nI read it back, and it matches the draft. To undo it, delete that file.", "saved"
