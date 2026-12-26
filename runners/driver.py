#!/usr/bin/env python3
"""Driver: hold the lease and stage files. Archive and quarantine are not built yet.

Settings come from the environment (see .env.example): MOB_NAS_ROOT,
MOB_LEASE_TTL_SECONDS, MOB_MAX_RETRIES.
Exit codes: 0 done, 1 stopped or failed, 2 usage error.
"""
import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path

import lease as leases
import validate

CHUNK = 1024 * 1024


class DriverError(Exception):
    """Refused before the attempt began; nothing is logged."""


class AttemptFailed(Exception):
    """The attempt is used up. Its reason goes to rejected.jsonl."""

    def __init__(self, reason, detail):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


def append_line(file, record):
    """Append one JSON line and flush it to disk."""
    data = (json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8")
    with open(file, "ab") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def hash_file(file):
    digest, size = hashlib.sha256(), 0
    with open(file, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def copy_file(src, temp):
    """Copy to a new file, flush it, and return the hash of what was read."""
    digest = hashlib.sha256()
    with open(src, "rb") as reader, open(temp, "xb") as writer:
        for chunk in iter(lambda: reader.read(CHUNK), b""):
            digest.update(chunk)
            writer.write(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    return digest.hexdigest()


def inside(root, folder, relative):
    """Resolve symlinks and '..', then require the result to be under root/folder."""
    resolved = (root / relative).resolve()
    if root / folder not in resolved.parents:
        raise AttemptFailed("path_denied", f"{validate.show(relative)} is outside {folder}/")
    return resolved


def read_records(run_dir, name, fields):
    records, errors = validate.read_jsonl(run_dir / name, fields, run_dir.name)
    if errors:
        raise DriverError("; ".join(errors))
    return records


def stage(nas_root, run_dir, owner, epoch, bead_id, attempt, src, sha256,
          ttl=900, max_retries=2, now=leases.utc_now):
    """Copy inbox/<name> to staging/<run-id>/a<attempt>/<name> and log it.

    Returns the ledger line. Repeating a completed or interrupted call is safe.
    """
    root, run_dir = Path(nas_root).resolve(), Path(run_dir).resolve()
    if not (root / "inbox").is_dir():
        raise DriverError("no inbox/ under MOB_NAS_ROOT (is the share mounted?)")
    if not validate.text(bead_id) or not validate.sha256(sha256):
        raise DriverError("bead id or sha256 is not valid")
    limit = min(validate.MAX_ATTEMPT, 1 + max_retries)
    if not 1 <= attempt <= limit:
        raise DriverError(f"attempt must be 1-{limit}; after that, quarantine")
    failed = max([rec["attempt"] for _, rec in
                  read_records(run_dir, "rejected.jsonl", validate.REJECTED)
                  if rec["bead_id"] == bead_id and rec["role"] == "driver"], default=0)
    if attempt != failed + 1:
        raise DriverError(f"{failed} failed attempt(s) logged, so the next is {failed + 1}")

    try:
        leases.renew(run_dir, owner, epoch, ttl, now)
        return _stage(root, run_dir, owner, epoch, bead_id, attempt, src, sha256, now)
    except (AttemptFailed, leases.LeaseLost) as exc:
        if not isinstance(exc, AttemptFailed):
            exc = AttemptFailed("lease_lost", str(exc))
        with leases.locked(run_dir):
            append_line(run_dir / "rejected.jsonl", {
                "v": 1, "ts": leases.stamp(now()), "run_id": run_dir.name,
                "bead_id": bead_id, "role": "driver", "attempt": attempt,
                "reason": exc.reason, "detail": exc.detail})
        raise exc


def _stage(root, run_dir, owner, epoch, bead_id, attempt, src, sha256, now):
    if not validate.path(src) or not src.startswith("inbox/"):
        raise AttemptFailed("path_denied", f"{validate.show(src)} is not an inbox/ path")
    source = inside(root, "inbox", src)
    if not source.is_file():
        raise DriverError(f"source is missing or not a file: {validate.show(src)}")
    # Keep subfolders so inbox/a/scan.pdf and inbox/b/scan.pdf cannot collide.
    dst = f"staging/{run_dir.name}/a{attempt}/{src[len('inbox/'):]}"
    target = inside(root, "staging", dst)

    temp = None
    try:
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(f".{uuid.uuid4().hex}.partial")
            if copy_file(source, temp) != sha256:
                raise AttemptFailed("hash_mismatch", "inbox file does not match the bead")

        # From here to the append, no other Driver can take over.
        with leases.locked(run_dir):
            current = leases.check(run_dir, owner, epoch, now)
            ledger = read_records(run_dir, "ledger.jsonl", validate.LEDGER)
            for _, rec in ledger:
                if (rec["bead_id"], rec["dst"], rec["sha256"]) == (bead_id, dst, sha256):
                    if not target.exists() or hash_file(target)[0] != sha256:
                        raise AttemptFailed("hash_mismatch", "logged staged file is missing or changed")
                    return rec
            record = {
                "v": 1, "seq": len(ledger) + 1, "ts": leases.stamp(now()),
                "run_id": run_dir.name, "bead_id": bead_id, "attempt": attempt,
                "owner": owner, "lease_epoch": epoch, "action": "stage",
                "src": src, "dst": dst, "sha256": sha256, "bytes": 0}
            # Apply every ledger rule before changing anything.
            errors = validate.check_record(record, validate.LEDGER, run_dir.name, "new line")
            errors = errors or validate.check_ledger(ledger + [("new line", record)], current)
            if errors:
                raise DriverError("; ".join(errors))

            if not target.exists():
                if temp is None:
                    raise DriverError("staged file disappeared; run the step again")
                os.rename(temp, target)
                temp = None
            digest, record["bytes"] = hash_file(target)
            if digest != sha256:
                raise AttemptFailed("hash_mismatch", "staged file does not match the bead")
            # Hashing takes time: the line must still fall inside the lease.
            leases.check(run_dir, owner, epoch, now)
            record["ts"] = leases.stamp(now())
            append_line(run_dir / "ledger.jsonl", record)
            return record
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def setting(name, default):
    value = os.environ.get(name, str(default))
    if not value.isdecimal():
        raise DriverError(f"{name} must be a whole number")
    return int(value)


def main(args):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("acquire", "renew", "release", "stage"):
        command = commands.add_parser(name)
        command.add_argument("run_dir", type=Path)
        command.add_argument("--owner", required=True)
        if name != "acquire":
            command.add_argument("--epoch", type=int, required=True)
        if name == "stage":
            command.add_argument("--bead", required=True)
            command.add_argument("--attempt", type=int, required=True)
            command.add_argument("--src", required=True, help="path relative to MOB_NAS_ROOT")
            command.add_argument("--sha256", required=True, help="expected hash from the bead")
    opts = parser.parse_args(args)
    if not opts.run_dir.is_dir():
        parser.error("run_dir is not a folder")
    try:
        ttl = setting("MOB_LEASE_TTL_SECONDS", 900)
        if opts.command == "acquire":
            result = leases.acquire(opts.run_dir, opts.owner, ttl)
        elif opts.command == "renew":
            result = leases.renew(opts.run_dir, opts.owner, opts.epoch, ttl)
        elif opts.command == "release":
            result = leases.release(opts.run_dir, opts.owner, opts.epoch)
        else:
            nas_root = os.environ.get("MOB_NAS_ROOT")
            if not nas_root:
                raise DriverError("MOB_NAS_ROOT is not set")
            result = stage(nas_root, opts.run_dir, opts.owner, opts.epoch, opts.bead,
                           opts.attempt, opts.src, opts.sha256, ttl,
                           setting("MOB_MAX_RETRIES", 2))
    except (DriverError, AttemptFailed, leases.LeaseError, OSError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
