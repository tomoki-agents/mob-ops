"""The explain skill: opens one page of this project, so the mob can explain it. No model is used here."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
# The only pages it can open. Not listed means not readable.
PAGES = {
    "overview": "CLAUDE.md",
    "next-steps": "HANDOFF.md",
    "design": "docs/design.md",
    "guardrails": "policies/guardrails.md",
    "talking-to-you": "policies/talking-to-you.md",
    "navigator-role": "roles/navigator.md",
    "scout-role": "roles/scout.md",
    "critic-role": "roles/critic.md",
    "driver-role": "roles/driver.md",
    "coach-role": "roles/coach.md",
    "mac-checkup-skill": "skills/mac_checkup/skill.md",
    "explain-skill": "skills/explain/skill.md",
    "model-test-results": "practice/README.md",
}
MOST = 20_000       # characters; a longer page would not fit in the model's memory

TITLE = "Explain"
CHECKS = tuple(PAGES)
LOOK_FIRST = False
ASKS = {name: f"read the {name} page" for name in PAGES}
WHY = "the answer is written there"

# Wording for the Navigator.
MENU = """explains one page about this project, mob-ops, in plain words. Only for questions about mob-ops itself:
  how the mob, its roles, rules, skills, or plans work. Explain every other topic yourself. The pages are its checks: overview (what works today: commands,
  sessions, clean-up, folders), next-steps, design (the whole plan), guardrails (safety rules), mac-checkup-skill and explain-skill (what
  each skill does), and one page for each role and for the model tests."""
HINT = "For explain, pick the one page that fits best."
TOPICS = "how mob-ops works"
OFFER = "explain how mob-ops works"


def read(name):
    """Return the text of one listed page."""
    path = ROOT / PAGES[name]
    if path.resolve() != path:
        raise OSError(f"{name} is a link to somewhere else")
    text = path.read_text(encoding="utf-8")
    if len(text) > MOST:
        raise OSError(f"{name} is too long to explain in one go")
    return text
