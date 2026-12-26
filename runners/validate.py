#!/usr/bin/env python3
"""Validate a run folder against policies/ledger-schema.md (v1).

Usage: python3 runners/validate.py runs/<run-id> [...]
Exit codes: 0 valid, 1 violations found, 2 usage error.

Read-only. Checks the records only; it does not open or hash files on the NAS.
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

MAX_ATTEMPT = 3
SHA256 = re.compile(r"[0-9a-f]{64}")
TIMESTAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
REASONS = {"duplicate", "missing_fact", "ambiguous", "hash_mismatch",
           "path_denied", "schema_invalid", "lease_lost", "other"}


def show(value):
    """Escape and shorten untrusted text so it is safe to print."""
    text = ascii(value)
    return text if len(text) <= 80 else text[:77] + "..."


# Field checks: each returns True when the value is acceptable.

def integer(low, high=None):
    # type() rather than isinstance(): bool is a subclass of int.
    return lambda v: type(v) is int and v >= low and (high is None or v <= high)


def text(v):
    return isinstance(v, str) and v != ""


def one_of(options):
    return lambda v: isinstance(v, str) and v in options


def sha256(v):
    return isinstance(v, str) and SHA256.fullmatch(v) is not None


def timestamp(v):
    if not isinstance(v, str) or not TIMESTAMP.fullmatch(v):
        return False
    try:
        datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def path(v):
    return (isinstance(v, str)
            and all(part not in ("", ".", "..") for part in v.split("/"))
            and all(ord(c) >= 32 and ord(c) != 127 for c in v))


LEDGER = {
    "v": integer(1, 1), "seq": integer(1), "ts": timestamp, "run_id": text,
    "bead_id": text, "attempt": integer(1, MAX_ATTEMPT), "owner": text,
    "lease_epoch": integer(1), "action": one_of({"stage", "archive", "quarantine"}),
    "src": path, "dst": path, "sha256": sha256, "bytes": integer(0),
}
LEASE = {
    "v": integer(1, 1), "run_id": text, "owner": text, "epoch": integer(1),
    "acquired_at": timestamp, "expires_at": timestamp,
    "released_at": lambda v: v is None or timestamp(v),
}
REJECTED = {
    "v": integer(1, 1), "ts": timestamp, "run_id": text, "bead_id": text,
    "role": one_of({"scout", "driver"}), "attempt": integer(0, MAX_ATTEMPT),
    "reason": one_of(REASONS), "detail": text,
}


def parse(raw):
    def unique_keys(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate field")
        return obj
    return json.loads(raw, object_pairs_hook=unique_keys)


def check_record(obj, fields, run_id, where):
    if not isinstance(obj, dict):
        return [f"{where}: expected a JSON object"]
    errors = [f"{where}: missing field {name}" for name in fields if name not in obj]
    errors += [f"{where}: unknown field {show(name)}" for name in obj if name not in fields]
    errors += [f"{where}: invalid {name}: {show(obj[name])}"
               for name, ok in fields.items() if name in obj and not ok(obj[name])]
    if text(obj.get("run_id")) and obj["run_id"] != run_id:
        errors.append(f"{where}: run_id {show(obj['run_id'])} does not match the folder")
    return errors


def read_text(file):
    """Return (text, errors); text is None if the file is absent or unreadable."""
    try:
        return file.read_bytes().decode("utf-8"), []
    except FileNotFoundError:
        return None, []
    except (OSError, UnicodeDecodeError) as exc:
        return None, [f"{file.name}: cannot read: {type(exc).__name__}"]


def read_jsonl(file, fields, run_id):
    """Return (records, errors). Each record is (location, object)."""
    content, errors = read_text(file)
    if not content:
        return [], errors
    # Not splitlines(): it also splits on characters that are legal inside JSON strings.
    lines = content.split("\n")
    if lines.pop() != "":
        errors.append(f"{file.name}: last line has no newline (interrupted write?)")
        lines = content.split("\n")
    records = []
    for number, line in enumerate(lines, 1):
        where = f"{file.name}:{number}"
        try:
            obj = parse(line)
        except (ValueError, RecursionError) as exc:
            errors.append(f"{where}: invalid JSON: {show(str(exc))}")
            continue
        errors += check_record(obj, fields, run_id, where)
        records.append((where, obj))
    return records, errors


def read_lease(file, run_id):
    content, errors = read_text(file)
    if content is None:
        return None, errors
    try:
        lease = parse(content)
    except (ValueError, RecursionError) as exc:
        return None, [f"{file.name}: invalid JSON: {show(str(exc))}"]
    errors = check_record(lease, LEASE, run_id, file.name)
    if errors:
        return None, errors
    # Timestamps share one fixed UTC format, so string order is time order.
    if lease["expires_at"] <= lease["acquired_at"]:
        errors.append(f"{file.name}: expires_at must be after acquired_at")
    if lease["released_at"] and lease["released_at"] < lease["acquired_at"]:
        errors.append(f"{file.name}: released_at is before acquired_at")
    return lease, errors


def flow_ok(rec):
    staging = f"staging/{rec['run_id']}/a{rec['attempt']}/"
    quarantine = f"quarantine/{rec['run_id']}/"
    sources, dst = {
        "stage": (("inbox/",), staging),
        "archive": ((staging,), "archive/"),
        "quarantine": ((staging, "inbox/"), quarantine),
    }[rec["action"]]
    return rec["src"].startswith(sources) and rec["dst"].startswith(dst)


def check_ledger(records, lease):
    """Rules that span ledger lines. Expects records that passed check_record."""
    errors = []
    owners = {}      # epoch -> owner
    hashes = {}      # bead_id -> sha256
    staged = {}      # staged path -> bead_id, until moved out
    finished = set()
    destinations = set()
    epoch = 0
    for number, (where, rec) in enumerate(records, 1):
        bead = rec["bead_id"]
        if rec["seq"] != number:
            errors.append(f"{where}: seq is {rec['seq']}, expected {number}")
        if rec["lease_epoch"] < epoch:
            errors.append(f"{where}: lease_epoch went backwards (stale writer)")
        epoch = max(epoch, rec["lease_epoch"])
        if owners.setdefault(rec["lease_epoch"], rec["owner"]) != rec["owner"]:
            errors.append(f"{where}: two owners share lease_epoch {rec['lease_epoch']}")
        if hashes.setdefault(bead, rec["sha256"]) != rec["sha256"]:
            errors.append(f"{where}: sha256 changed for bead {show(bead)}")
        if not flow_ok(rec):
            errors.append(f"{where}: {rec['action']} does not allow this src and dst")
        if rec["dst"] in destinations:
            errors.append(f"{where}: dst was already written: {show(rec['dst'])}")
        destinations.add(rec["dst"])
        if bead in finished:
            errors.append(f"{where}: bead {show(bead)} was already archived or quarantined")
        if rec["action"] == "stage":
            staged[rec["dst"]] = bead
        else:
            finished.add(bead)
            if rec["src"].startswith("staging/") and staged.pop(rec["src"], None) != bead:
                errors.append(f"{where}: src was not staged for this bead: {show(rec['src'])}")
        if lease is not None:
            errors += check_against_lease(where, rec, lease)
    return errors


def check_against_lease(where, rec, lease):
    if rec["lease_epoch"] > lease["epoch"]:
        return [f"{where}: lease_epoch is newer than lease.json"]
    if rec["lease_epoch"] < lease["epoch"]:
        return []  # Earlier lease: its times are no longer on file.
    errors = []
    if rec["owner"] != lease["owner"]:
        errors.append(f"{where}: owner does not match lease.json")
    end = min(lease["expires_at"], lease["released_at"] or lease["expires_at"])
    if not lease["acquired_at"] <= rec["ts"] <= end:
        errors.append(f"{where}: written outside the lease period")
    return errors


def validate_run(run_dir):
    """Return a list of violations; an empty list means the run is valid."""
    run_dir = Path(run_dir).resolve()
    names = ("ledger.jsonl", "lease.json", "rejected.jsonl")
    if not any((run_dir / name).exists() for name in names):
        return ["no ledger.jsonl, lease.json, or rejected.jsonl found"]
    run_id = run_dir.name
    ledger, ledger_errors = read_jsonl(run_dir / "ledger.jsonl", LEDGER, run_id)
    lease, lease_errors = read_lease(run_dir / "lease.json", run_id)
    _, rejected_errors = read_jsonl(run_dir / "rejected.jsonl", REJECTED, run_id)
    errors = ledger_errors + lease_errors + rejected_errors
    if ledger and not (run_dir / "lease.json").exists():
        errors.append("lease.json: missing, but the ledger has entries")
    # Cross-line rules need well-formed lines; report the basic errors first.
    if not ledger_errors:
        errors += check_ledger(ledger, lease)
    return errors


def main(args):
    if not args or any(arg.startswith("-") for arg in args):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    failed = False
    for arg in args:
        if not Path(arg).is_dir():
            print(f"{arg}: not a folder", file=sys.stderr)
            return 2
        errors = validate_run(arg)
        failed = failed or bool(errors)
        print(f"{arg}: {'INVALID' if errors else 'ok'}")
        for error in errors:
            print(f"  {error}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
