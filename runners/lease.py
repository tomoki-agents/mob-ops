"""Single-writer lease for a run folder. See policies/ledger-schema.md (v1).

A lease is identified by (owner, epoch). The run folder must be on local disk:
flock is not dependable on network shares.
"""
import contextlib
import fcntl
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import validate

FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class LeaseError(Exception):
    """The lease cannot be acquired, or its file cannot be trusted."""


class LeaseLost(LeaseError):
    """The caller does not hold the lease and must stop writing."""


def utc_now():
    return datetime.now(timezone.utc)


def stamp(moment):
    return moment.strftime(FORMAT)


@contextlib.contextmanager
def locked(folder, name="lease.lock"):
    """Hold an exclusive lock file. Not re-entrant: nesting the same one deadlocks."""
    with open(Path(folder) / name, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield  # Closing the file releases the lock.


def read(run_dir):
    """Return the lease, or None if there has never been one."""
    run_dir = Path(run_dir).resolve()
    lease, errors = validate.read_lease(run_dir / "lease.json", run_dir.name)
    if errors:
        raise LeaseError("; ".join(errors))
    return lease


def write(run_dir, lease):
    target = Path(run_dir) / "lease.json"
    temp = target.with_name("lease.json.tmp")  # Safe to reuse: the lock is held.
    with open(temp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(lease, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, target)


def check(run_dir, owner, epoch, now=utc_now):
    """Return the lease if the caller holds it, else raise LeaseLost.

    Hold the lock across this call and the write it protects.
    """
    lease = read(run_dir)
    if lease is None or (lease["owner"], lease["epoch"]) != (owner, epoch):
        raise LeaseLost("lease is held by another owner or epoch")
    if lease["released_at"] is not None:
        raise LeaseLost("lease was released")
    if not lease["acquired_at"] <= stamp(now()) < lease["expires_at"]:
        raise LeaseLost("lease expired")
    return lease


def acquire(run_dir, owner, ttl, now=utc_now):
    run_dir = Path(run_dir).resolve()
    if not owner or ttl < 1:
        raise LeaseError("owner must not be empty and ttl must be at least 1 second")
    with locked(run_dir):
        old = read(run_dir)
        moment = now()
        if old is None:
            # Restarting at epoch 1 would let a stale writer look current.
            ledger = run_dir / "ledger.jsonl"
            if ledger.exists() and ledger.stat().st_size:
                raise LeaseError("lease.json is missing, but the ledger has entries")
        elif old["released_at"] is None and stamp(moment) < old["expires_at"]:
            raise LeaseError(f"held by {validate.show(old['owner'])} until {old['expires_at']}")
        lease = {
            "v": 1, "run_id": run_dir.name, "owner": owner,
            "epoch": old["epoch"] + 1 if old else 1,
            "acquired_at": stamp(moment),
            "expires_at": stamp(moment + timedelta(seconds=ttl)),
            "released_at": None,
        }
        write(run_dir, lease)
        return lease


def renew(run_dir, owner, epoch, ttl, now=utc_now):
    """Extend a live lease. An expired one must be acquired again."""
    if ttl < 1:
        raise LeaseError("ttl must be at least 1 second")
    with locked(run_dir):
        lease = check(run_dir, owner, epoch, now)
        expires = stamp(now() + timedelta(seconds=ttl))
        lease["expires_at"] = max(lease["expires_at"], expires)  # Never shorten.
        write(run_dir, lease)
        return lease


def release(run_dir, owner, epoch, now=utc_now):
    with locked(run_dir):
        lease = check(run_dir, owner, epoch, now)
        lease["released_at"] = stamp(now())
        write(run_dir, lease)
        return lease
