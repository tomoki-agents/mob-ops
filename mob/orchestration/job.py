"""A big job: the Navigator plans it, and after each go from the user one slice is done. It opens no files.
A job is a plain dict, so it can be saved after every step: request, goal, slices, step, found, draft, unknown,
corrections, firm (the plan can't be skipped), and change (it would change something)."""
from ..domain import chat, draft, plan
from ..domain.forms import OutOfScope
from ..domain.size import CHANGES


def make(mob, request, found, note=""):
    """Write the plan. Returns the job. Code brings its own simple plan if the model's can't be used."""
    given = chat.given(f"The conversation so far:\n{note}\n\n" if note else "", request, layout=False)
    made = agreed_shape(mob, given, ()) or plan.simple(request, mob.skills)
    return {"request": request, "goal": chat.clean(made["goal"]), "slices": made["slices"], "step": 0, "found": [], "draft": "",
            "unknown": [], "corrections": [], "firm": found.firm, "change": CHANGES in found.reasons}


def agreed_shape(mob, given, before):
    """Ask for a plan, at most twice. Returns None if neither could be used."""
    known = given
    for _ in (1, 2):
        try:
            made, seconds = mob.ask("navigator", plan.task(mob.skills), given, plan.plan_form(mob.skills))
        except OutOfScope as exc:
            mob.thread.log("code", "plan refused", problems=[str(exc)])
            return None
        slices = [{name: chat.clean(text) for name, text in item.items()} for item in made["slices"]]
        made = {"goal": made["goal"], "slices": plan.tidy(slices, before)}
        problems = plan.check(made, known, before)
        if not problems:
            mob.show("NAVIGATOR", f"wrote a plan  ({seconds}s)")
            return made
        mob.thread.log("code", "plan refused", problems=problems)
        given += "\n\nYour plan was refused. Fix this:\n" + "\n".join(f"- {problem}" for problem in problems)
    return None


def change(mob, job, correction):
    """Plan the rest again, the way the user asked. What is done stays done. Returns (message, result)."""
    before = job["slices"][:job["step"]]
    given = f"The user's request:\n{job['request']}\n\nThe plan now:\n{plan.show(job)}\n\nThe user wants this changed:\n{correction}"
    if before:
        given += f"\n\nSlices 1 to {len(before)} are done. Write only the slices that come after them."
    job["corrections"].append(correction)   # Kept word for word, so the workers see it even if the plan misses the point.
    made = agreed_shape(mob, given, before)
    mob.memory = plan.short(job)
    if not made:
        return f"I kept your change in mind, but couldn't rewrite the plan. It is still this one:\n\n{plan.show(job)}", "needs a plan"
    job.update(goal=chat.clean(made["goal"]), slices=before + made["slices"])
    mob.memory = plan.short(job)
    return f"Here's the new plan:\n\n{plan.show(job)}", "needs a plan"


def work(mob, job):
    """Do the next slice. The job moves on only if the slice was finished. Returns (message, result)."""
    item, number = job["slices"][job["step"]], job["step"] + 1
    mob.thread.log("code", "slice", number=number, owner=item["owner"], does=item["does"])
    mob.show("NAVIGATOR", f"Slice {number} of {len(job['slices'])}: asking the {item['owner']}")
    if plan.changes(item):
        mob.memory = plan.short(job)
        return f"Slice {number} would change something: {item['does']}\nI can't change anything yet, so I stopped here. Nothing was changed.", \
            "stopped"
    before = len(job["found"])
    text, result = {plan.SCOUT: look, plan.DRIVER: write, plan.CRITIC: review}[item["owner"]](mob, job, item)
    job["step"] = number
    mob.memory = plan.short(job)
    empty = item["owner"] == plan.SCOUT and len(job["found"]) == before
    title = f"Slice {number} found nothing to use" if empty else f"Slice {number} is done"
    return f"{title}: {item['does']}\n\n{text}", result


def look(mob, job, item):
    """The Scout looks, the same way as for a question in the chat. Only what a tool showed counts as found."""
    writing = any(later["owner"] == plan.DRIVER for later in job["slices"][job["step"] + 1:])
    text, result = mob.look_up(item["ask"].strip() or item["does"], writing)
    if result not in ("answered", "no recipe", "stopped") and not mob.nothing:
        job["found"].append(mob.source or text)
    return text, result


def drafted(mob, job, item, problems=()):
    """Have the Driver write, and code check it. Returns the draft, or None after two that were refused."""
    given = draft.given(job, item)
    for attempt in (1, 2):
        if problems:
            given += "\n\nFix this in the draft, and keep the rest:\n" + "\n".join(f"- {problem}" for problem in problems)
        made, seconds = mob.ask("driver", draft.TASK, given, draft.FORM)
        problems = draft.check(made)
        if not problems:
            mob.show("DRIVER", f"wrote a draft  ({seconds}s)")
            return {"text": chat.clean(made["text"]), "unknown": [chat.clean(line) for line in made["unknown"] if line.strip()]}
        mob.thread.log("code", "draft refused", attempt=attempt, problems=problems)
        mob.show("CODE", "found a mistake: " + "; ".join(problems))
    return None


def write(mob, job, item):
    made = drafted(mob, job, item)
    if not made:
        raise mob.stop("The Driver couldn't write a draft that passes my checks, so I stopped.")
    job.update(draft=made["text"], unknown=made["unknown"])
    return draft.show(job["draft"], job["unknown"]), "answered"


def review(mob, job, item):
    """The Critic reads the draft, the Driver fixes it once, and the Critic reads it again. What is left goes to the user."""
    problems, fixed = judged(mob, job, item), []
    if problems:
        made = drafted(mob, job, item, problems)
        if made:
            fixed = problems
            job.update(draft=made["text"], unknown=made["unknown"])
            problems = judged(mob, job, item)
    if not fixed and not problems:
        return "The Critic found no mistakes in the draft above.", "answered"
    lines = ["The Critic asked for:"] + [f"- {text}" for text in fixed] + ["", "The draft now:", ""] if fixed else []
    text = "\n".join(lines) + draft.show(job["draft"], job["unknown"])
    if problems:
        text += "\n\nThe Critic still sees this, so please decide:\n" + "\n".join(f"- {problem}" for problem in problems)
    return text, "answered"


def judged(mob, job, item):
    answer, seconds = mob.ask("critic", draft.CRITIC_TASK, draft.given(job, item), draft.CRITIC_FORM)
    problems = [chat.clean(text) for text in answer["problems"] if text.strip()]
    mob.show("CRITIC", f"{'; '.join(problems) or 'found no mistakes'}  ({seconds}s)")
    return problems
