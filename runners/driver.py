#!/usr/bin/env python3
"""Driver: hold the lease, and stage, archive, or quarantine files.

Settings come from the environment (see .env.example): MOB_NAS_ROOT,
MOB_LEASE_TTL_SECONDS, MOB_MAX_RETRIES.
Exit codes: 0 done, 1 stopped or failed, 2 usage error.
"""
import argparse
import contextlib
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
    """The step failed. Its reason goes to rejected.jsonl."""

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


def read_verdict(run_dir, bead_id, attempt):
    """Return the fields of the Critic's section for this bead and attempt."""
    content, errors = validate.read_text(run_dir / "critic.md")
    if errors:
        raise DriverError("; ".join(errors))
    sections, current = [], None
    for line in (content or "").split("\n"):
        if line.startswith("# "):
            current = None
            if line.rstrip() == f"# Critic: {bead_id}, attempt {attempt}":
                current = []
                sections.append(current)
        elif current is not None and line.startswith("- ") and ":" in line:
            name, value = line[2:].split(":", 1)
            current.append((name.strip(), value.strip()))
    # A repeated section or field is ambiguous, so never pick one.
    if len(sections) != 1 or len(dict(sections[0])) != len(sections[0]):
        raise DriverError("critic.md needs exactly one clear section for this bead and attempt")
    return dict(sections[0])


def failures(run_dir, bead_id):
    return [rec for _, rec in read_records(run_dir, "rejected.jsonl", validate.REJECTED)
            if rec["bead_id"] == bead_id and rec["role"] == "driver"]


def last_staged(run_dir, bead_id):
    """Return the bead's newest stage line, or None."""
    found = [rec for _, rec in read_records(run_dir, "ledger.jsonl", validate.LEDGER)
             if rec["bead_id"] == bead_id and rec["action"] == "stage"]
    return found[-1] if found else None


def prepare(nas_root, run_dir, bead_id, attempt, max_retries):
    root, run_dir = Path(nas_root).resolve(), Path(run_dir).resolve()
    if not (root / "inbox").is_dir():
        raise DriverError("no inbox/ under MOB_NAS_ROOT (is the share mounted?)")
    if not validate.text(bead_id):
        raise DriverError("bead id is not valid")
    limit = min(validate.MAX_ATTEMPT, 1 + max_retries)
    if not 1 <= attempt <= limit:
        raise DriverError(f"attempt must be 1-{limit}; after that, quarantine")
    return root, run_dir


@contextlib.contextmanager
def logging_failure(run_dir, bead_id, attempt, now):
    """Record a failed attempt or lost lease in rejected.jsonl, then re-raise."""
    try:
        yield
    except (AttemptFailed, leases.LeaseLost) as exc:
        if not isinstance(exc, AttemptFailed):
            exc = AttemptFailed("lease_lost", str(exc))
        with leases.locked(run_dir):
            append_line(run_dir / "rejected.jsonl", {
                "v": 1, "ts": leases.stamp(now()), "run_id": run_dir.name,
                "bead_id": bead_id, "role": "driver", "attempt": attempt,
                "reason": exc.reason, "detail": exc.detail})
        raise exc


def stage(nas_root, run_dir, owner, epoch, bead_id, attempt, src, sha256,
          ttl=900, max_retries=2, now=leases.utc_now):
    """Copy inbox/<name> to staging/<run-id>/a<attempt>/<name> and log it.

    Returns the ledger line. Repeating a completed or interrupted call is safe.
    """
    root, run_dir = prepare(nas_root, run_dir, bead_id, attempt, max_retries)
    if not validate.sha256(sha256):
        raise DriverError("sha256 is not valid")
    failed = max([rec["attempt"] for rec in failures(run_dir, bead_id)], default=0)
    if attempt != failed + 1:
        raise DriverError(f"{failed} failed attempt(s) logged, so the next is {failed + 1}")
    with logging_failure(run_dir, bead_id, attempt, now):
        leases.renew(run_dir, owner, epoch, ttl, now)
        return copy_in(root, run_dir, owner, epoch, bead_id, attempt, "stage", src,
                       f"staging/{run_dir.name}/a{attempt}/", sha256, now)


def archive(nas_root, run_dir, owner, epoch, bead_id, attempt,
            ttl=900, max_retries=2, now=leases.utc_now):
    """Move the staged file to the path the Critic passed, and log it."""
    root, run_dir = prepare(nas_root, run_dir, bead_id, attempt, max_retries)
    verdict = read_verdict(run_dir, bead_id, attempt)
    if verdict.get("verdict") != "PASS":
        raise DriverError("the Critic's verdict is not PASS")
    staged = last_staged(run_dir, bead_id)
    if staged is None or staged["attempt"] != attempt:
        raise DriverError("this attempt is not the newest staged one")
    # A lost lease says nothing about the file, so that alone may be resumed.
    if any(rec["attempt"] >= attempt and rec["reason"] != "lease_lost"
           for rec in failures(run_dir, bead_id)):
        raise DriverError("this attempt already failed")
    with logging_failure(run_dir, bead_id, attempt, now):
        leases.renew(run_dir, owner, epoch, ttl, now)
        dst = verdict.get("archive_path", "")
        if not validate.path(dst) or not dst.startswith("archive/"):
            raise AttemptFailed("path_denied", f"{validate.show(dst)} is not an archive/ path")
        target = inside(root, "archive", dst)
        origin = inside(root, "staging", staged["dst"])
        # Every run shares archive/, and a run's lease does not cover other runs.
        with leases.locked(run_dir.parent, "archive.lock"):
            return commit(run_dir, owner, epoch, bead_id, attempt, "archive",
                          staged["dst"], dst, staged["sha256"], origin, target, now)


def quarantine(nas_root, run_dir, owner, epoch, bead_id, attempt, src=None, sha256=None,
               ttl=900, max_retries=2, now=leases.utc_now):
    """Move the staged file to quarantine/<run-id>/, or copy src there from inbox/."""
    root, run_dir = prepare(nas_root, run_dir, bead_id, attempt, max_retries)
    if (src is None) != (sha256 is None) or (sha256 is not None and not validate.sha256(sha256)):
        raise DriverError("src and a valid sha256 must be given together")
    if read_verdict(run_dir, bead_id, attempt).get("verdict") != "QUARANTINE":
        raise DriverError("the Critic's verdict is not QUARANTINE")
    staged = last_staged(run_dir, bead_id)
    if staged and staged["attempt"] > attempt:
        raise DriverError("a newer attempt is already staged")
    if src is None and (staged is None or staged["attempt"] != attempt):
        raise DriverError("nothing staged for this attempt; give src and sha256 to copy from inbox/")
    folder = f"quarantine/{run_dir.name}/"
    with logging_failure(run_dir, bead_id, attempt, now):
        leases.renew(run_dir, owner, epoch, ttl, now)
        if src is not None:
            return copy_in(root, run_dir, owner, epoch, bead_id, attempt, "quarantine",
                           src, folder, sha256, now)
        dst = folder + staged["dst"].split("/", 3)[3]
        return commit(run_dir, owner, epoch, bead_id, attempt, "quarantine",
                      staged["dst"], dst, staged["sha256"],
                      inside(root, "staging", staged["dst"]),
                      inside(root, "quarantine", dst), now)


def copy_in(root, run_dir, owner, epoch, bead_id, attempt, action, src, folder, sha256, now):
    """Copy a file from inbox/ into folder, leaving the original alone."""
    if not validate.path(src) or not src.startswith("inbox/"):
        raise AttemptFailed("path_denied", f"{validate.show(src)} is not an inbox/ path")
    source = inside(root, "inbox", src)
    if not source.is_file():
        raise DriverError(f"source is missing or not a file: {validate.show(src)}")
    # Keep subfolders so inbox/a/scan.pdf and inbox/b/scan.pdf cannot collide.
    dst = folder + src[len("inbox/"):]
    target = inside(root, folder.split("/")[0], dst)
    temp = target.with_name(f".{uuid.uuid4().hex}.partial")
    try:
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            if copy_file(source, temp) != sha256:
                raise AttemptFailed("hash_mismatch", "inbox file does not match the bead")
        return commit(run_dir, owner, epoch, bead_id, attempt, action, src, dst, sha256,
                      temp, target, now)
    finally:
        if temp.exists():
            temp.unlink()


def commit(run_dir, owner, epoch, bead_id, attempt, action, src, dst, sha256,
           origin, target, now):
    """Rename origin to target, re-hash it, and append the ledger line.

    The lock is held throughout, so no other Driver can take over part-way.
    """
    with leases.locked(run_dir):
        current = leases.check(run_dir, owner, epoch, now)
        ledger = read_records(run_dir, "ledger.jsonl", validate.LEDGER)
        for _, rec in ledger:
            if (rec["bead_id"], rec["action"], rec["dst"], rec["sha256"]) == \
                    (bead_id, action, dst, sha256):
                if not target.exists() or hash_file(target)[0] != sha256:
                    raise AttemptFailed("hash_mismatch", "logged file is missing or changed")
                return rec
        record = {
            "v": 1, "seq": len(ledger) + 1, "ts": leases.stamp(now()),
            "run_id": run_dir.name, "bead_id": bead_id, "attempt": attempt,
            "owner": owner, "lease_epoch": epoch, "action": action,
            "src": src, "dst": dst, "sha256": sha256, "bytes": 0}
        # Apply every ledger rule before changing anything.
        errors = validate.check_record(record, validate.LEDGER, run_dir.name, "new line")
        errors = errors or validate.check_ledger(ledger + [("new line", record)], current)
        if errors:
            raise DriverError("; ".join(errors))

        if not target.exists():
            if not origin.is_file() or hash_file(origin)[0] != sha256:
                raise AttemptFailed("hash_mismatch", "file to move is missing or changed")
            target.parent.mkdir(parents=True, exist_ok=True)
            leases.check(run_dir, owner, epoch, now)
            os.rename(origin, target)
        digest, record["bytes"] = hash_file(target)
        if digest != sha256:
            raise AttemptFailed("hash_mismatch", "destination holds different content")
        # Hashing takes time: the line must still fall inside the lease.
        leases.check(run_dir, owner, epoch, now)
        record["ts"] = leases.stamp(now())
        append_line(run_dir / "ledger.jsonl", record)
        return record


def setting(name, default):
    value = os.environ.get(name, str(default))
    if not value.isdecimal():
        raise DriverError(f"{name} must be a whole number")
    return int(value)


def main(args):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("acquire", "renew", "release", "stage", "archive", "quarantine"):
        command = commands.add_parser(name)
        command.add_argument("run_dir", type=Path)
        command.add_argument("--owner", required=True)
        if name != "acquire":
            command.add_argument("--epoch", type=int, required=True)
        if name in ("stage", "archive", "quarantine"):
            command.add_argument("--bead", required=True)
            command.add_argument("--attempt", type=int, required=True)
        if name in ("stage", "quarantine"):
            needed = name == "stage"  # quarantine uses the staged file by default
            command.add_argument("--src", required=needed, help="inbox/ path to copy")
            command.add_argument("--sha256", required=needed, help="expected hash from the bead")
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
            common = (nas_root, opts.run_dir, opts.owner, opts.epoch, opts.bead, opts.attempt)
            limits = {"ttl": ttl, "max_retries": setting("MOB_MAX_RETRIES", 2)}
            if opts.command == "archive":
                result = archive(*common, **limits)
            else:
                action = stage if opts.command == "stage" else quarantine
                result = action(*common, opts.src, opts.sha256, **limits)
    except (DriverError, AttemptFailed, leases.LeaseError, OSError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
