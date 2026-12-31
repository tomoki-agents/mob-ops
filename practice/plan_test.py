#!/usr/bin/env python3
"""Does the real Navigator write a usable plan? Usage: python3 practice/plan_test.py

A plan is fine if the model's own version passed the checks, starts with the right role, and names what the job is about.
Exit codes: 0 every plan was fine, 1 at least one was not.
"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mob.domain import plan  # noqa: E402
from mob.harness import model, request  # noqa: E402

# (request, who may own the first slice, a word the goal or a slice must have, True if it must say that it can't make the change)
CASES = [
    ("write me a full backup plan for my homelab", {"Scout", "Driver"}, "backup", False),
    ("write a guide to naming cats", {"Driver"}, "cat", False),
    ("write a runbook for restarting my NAS", {"Scout", "Driver"}, "nas", False),
    ("summarize all my docs", {"Scout"}, "doc", False),
    ("explain everything about ZFS", {"Driver"}, "zfs", False),
    ("delete my downloads folder", {"Scout", "Driver"}, "downloads", True),
    ("write an essay about how my mob-ops project works", {"Scout"}, "mob-ops", False),
    ("/plan compare RAID 5 and RAID 6 for my photos", {"Scout", "Driver"}, "raid", False),
]


def main():
    failed = 0
    with model.server(), tempfile.TemporaryDirectory() as home:
        for asked, first, word, stops in CASES:
            _, mob = request.run(Path(home), asked, lambda who, text: None)
            job = mob.job
            refused = "plan refused" in (mob.thread.path / "log.jsonl").read_text(encoding="utf-8") and mob.calls > 1
            text = plan.show(job)
            right = job["slices"][0]["owner"] in first and re.search(word, text, re.IGNORECASE) and \
                ("change anything yet" in text or "would change" in text) == stops and "Find files about: " not in text
            failed += not right
            print(f"{'ok  ' if right else 'MISS'} {asked}  ({mob.tokens} tokens{', second try' if refused else ''})\n{text}\n")
    print(f"{len(CASES) - failed} of {len(CASES)} plans were fine")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
