#!/usr/bin/env python3
"""Critic: deterministic checks on a staged document. Read-only.

Usage: python3 runners/critic.py runs/<run-id> --bead <bead_id> --attempt <n>
Needs MOB_NAS_ROOT. Prints the results as JSON; it does not write critic.md.
Exit codes: 0 every check passed, 1 a check failed, 2 the checks could not run.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import files
import validate

# "Unknown values are null", but catch the usual stand-ins too.
PLACEHOLDERS = {"", "null", "none", "unknown", "n/a", "na", "tbd", "?", "-"}
REQUIRED = {
    "tax_year": re.compile(r"(19|20)[0-9]{2}"),
    "property": re.compile(r"[a-z0-9][a-z0-9-]*"),
    "currency": re.compile(r"[A-Z]{3}"),
    "total": re.compile(r"-?[0-9]+(\.[0-9]{1,3})?"),
}
EVIDENCE = re.compile(r"p[0-9]+\b[^:]*:\s*\S.*")


class CheckError(Exception):
    """The checks could not run."""


def read_bead(run_dir, bead_id):
    """Return (header, facts, problems). Values are literal text, not YAML."""
    if not validate.path(bead_id) or "/" in bead_id:
        return {}, {}, ["bead id is not a plain name"]
    content, errors = validate.read_text(run_dir / "beads" / f"{bead_id}.bead.md")
    if content is None:
        return {}, {}, errors or ["bead file is missing"]
    lines = [line.strip() for line in content.split("\n")]
    if lines[0] != "---" or "---" not in lines[1:]:
        return {}, {}, ["bead has no header block"]
    end = lines.index("---", 1)
    header, facts, problems = {}, {}, []
    for line in lines[1:end]:
        name, _, value = line.partition(":")
        if name in header:
            problems.append(f"repeated header field {validate.show(name)}")
        header[name] = value.strip()
    in_facts = False
    for line in lines[end + 1:]:
        if line.startswith("#"):
            in_facts = line == "## Facts"
        elif in_facts and line.startswith("|"):
            cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]]
            if len(cells) != 4:
                problems.append(f"facts row needs 4 cells: {validate.show(line)}")
                continue
            if cells[0] in facts:
                problems.append(f"repeated fact {validate.show(cells[0])}")
            facts[cells[0]] = (cells[2].strip('"'), cells[3])
    return header, facts, problems


def check_facts(facts):
    problems = []
    for name, pattern in REQUIRED.items():
        value, evidence = facts.get(name, ("", ""))
        if value.lower() in PLACEHOLDERS:
            problems.append(f"{name} is missing")
        elif not pattern.fullmatch(value):
            problems.append(f"{name} is not in the expected form: {validate.show(value)}")
        elif not EVIDENCE.fullmatch(evidence):
            problems.append(f"{name} has no page evidence, such as p1: \"...\"")
    return problems


def check_layout(facts, planned):
    """Require archive/<tax_year>/<property>/, once both facts are usable."""
    year, place = (facts.get(name, ("", ""))[0] for name in ("tax_year", "property"))
    if not REQUIRED["tax_year"].fullmatch(year) or not REQUIRED["property"].fullmatch(place):
        return []  # Already reported by check_facts.
    folder = f"archive/{year}/{place}/"
    return [] if planned.startswith(folder) else [f"planned archive path is not under {folder}"]


def check(nas_root, run_dir, bead_id, attempt):
    """Return {check name: [problems]}. An empty list means the check passed."""
    root, run_dir = Path(nas_root).resolve(), Path(run_dir).resolve()
    if not (root / "inbox").is_dir():
        raise CheckError("no inbox/ under MOB_NAS_ROOT (is the share mounted?)")
    header, facts, problems = read_bead(run_dir, bead_id)
    for name, expected in (("bead_id", bead_id), ("run_id", run_dir.name)):
        if header and header.get(name) != expected:
            problems.append(f"{name} in the bead does not match")
    results = {"bead": problems, "records": validate.validate_run(run_dir),
               "facts": check_facts(facts), "paths": [], "hashes": [],
               "archive_path": check_layout(facts, header.get("planned_dst", ""))}

    # Damaged records are reported above; here they just mean no usable stage line.
    ledger, errors = validate.read_jsonl(run_dir / "ledger.jsonl", validate.LEDGER, run_dir.name)
    stages = [] if errors else [rec for _, rec in ledger
                                if rec["bead_id"] == bead_id and rec["action"] == "stage"]
    staged = stages[-1] if stages and stages[-1]["attempt"] == attempt else None
    if staged is None:
        results["hashes"].append("this attempt is not the newest staged one")
    elif header.get("source") != staged["src"]:
        results["paths"].append("bead source differs from the ledger")

    located = {}
    for name, folder, relative in (
            ("source", "inbox", header.get("source", "")),
            ("staged", "staging", staged["dst"] if staged else None),
            ("archive", "archive", header.get("planned_dst", ""))):
        try:
            if relative is not None:
                located[name] = files.inside(root, folder, relative)
        except files.PathDenied as exc:
            results["paths"].append(str(exc))

    expected = header.get("sha256", "")
    if staged and staged["sha256"] != expected:
        results["hashes"].append("bead sha256 differs from the ledger")

    def matches(name):
        try:
            return files.hash_file(located[name])[0] == expected
        except OSError:
            return False
    archived = "archive" in located and located["archive"].exists()
    same = archived and matches("archive")
    if archived and not same:
        results["archive_path"].append("planned archive path holds a different file")
    if "source" in located and not matches("source"):
        results["hashes"].append("inbox file is missing or differs from the bead")
    if "staged" in located and not matches("staged"):
        # After an interrupted archive, the file is already at its destination.
        if located["staged"].exists() or not same:
            results["hashes"].append("staged file is missing or differs from the bead")
    return results


def main(args):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--bead", required=True)
    parser.add_argument("--attempt", type=int, required=True)
    opts = parser.parse_args(args)
    try:
        if not opts.run_dir.is_dir():
            raise CheckError("run_dir is not a folder")
        if not os.environ.get("MOB_NAS_ROOT"):
            raise CheckError("MOB_NAS_ROOT is not set")
        results = check(os.environ["MOB_NAS_ROOT"], opts.run_dir, opts.bead, opts.attempt)
    except (CheckError, OSError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    failed = [name for name, problems in results.items() if problems]
    print(json.dumps({"bead_id": opts.bead, "attempt": opts.attempt,
                      "failed_checks": failed, "problems": results}, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
