"""Loads the skills on the approved list, and only those. Any other folder in skills/ is never run."""
import functools
import importlib
import re
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent.parent / "policies" / "approved-skills.txt"
NEEDS = ("TITLE", "CHECKS", "MENU", "HINT", "TOPICS", "OFFER", "LOOK_FIRST", "ASKS", "WHY")
READINGS = ("LABELS", "WORDS", "SUBJECTS", "SOURCE", "look")    # for a skill without read() or search()


class SkillError(Exception):
    """The approved list, or a skill on it, is not usable. The message is shown to the user."""


@functools.lru_cache(maxsize=None)  # Read once, so the list can't change in the middle of a chat.
def skills(file=LIST):
    """Return {recipe name: skill}, in the order of the list."""
    try:
        lines = [line.strip() for line in file.read_text(encoding="utf-8").splitlines()]
    except (OSError, ValueError):
        raise SkillError(f"I can't read the approved skills list: {file}") from None
    found, checks = {}, set()
    for name in lines:
        if not name or name.startswith("#"):
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise SkillError(f"{ascii(name)} on the approved list is not a skill folder name.")
        try:
            skill = importlib.import_module(f"skills.{name}.skill")
        except Exception as exc:  # A broken skill can fail in any way.
            raise SkillError(f"The approved skill {name} didn't load: {exc}") from exc
        missing = [need for need in NEEDS + (() if hasattr(skill, "read") else ("open_file",) if hasattr(skill, "search") else READINGS)
                   if not hasattr(skill, need)]
        if missing:
            raise SkillError(f"The approved skill {name} is missing: {', '.join(missing)}")
        if checks & set(skill.CHECKS):
            raise SkillError(f"The approved skill {name} uses a check name that another skill has.")
        checks |= set(skill.CHECKS)
        found[name.replace("_", "-")] = skill
    if not found:
        raise SkillError("No skill is approved yet. Add one to policies/approved-skills.txt")
    return found
