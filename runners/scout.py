#!/usr/bin/env python3
"""Scout: list inbox/ and flag exact duplicates. Writes nothing.

Usage: MOB_NAS_ROOT=/path/to/share python3 runners/scout.py
Prints JSON. An exact duplicate has the same SHA-256 as a file in archive/ or
an earlier file in inbox/. Hidden files and symlinks are skipped, not followed.
Exit codes: 0 complete, 1 some files could not be checked, 2 could not run.
"""
import argparse
import json
import os
import stat
import sys
from pathlib import Path

import files
import validate

HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"mif1", b"msf1"}


class ScoutError(Exception):
    """The scan could not run."""


def file_type(head):
    """Identify a file by its first bytes; its name is untrusted."""
    for magic, name in ((b"%PDF-", "pdf"), (b"\xff\xd8\xff", "jpeg"),
                        (b"\x89PNG\r\n\x1a\n", "png"), (b"II*\0", "tiff"), (b"MM\0*", "tiff")):
        if head.startswith(magic):
            return name
    if head[4:8] == b"ftyp" and head[8:12] in HEIF_BRANDS:
        return "heif"
    return "unknown" if head else "empty"


def walk(root, folder, skipped, problems):
    """Return sorted (relative path, stat) pairs for the regular files in folder."""
    top = root / folder
    if top.is_symlink():
        raise ScoutError(f"{folder}/ is a symlink")
    found = []

    def failed(exc):
        problems.append(f"cannot list {validate.show(os.path.relpath(exc.filename, root))}: "
                        f"{type(exc).__name__}")
    for parent, folders, names in os.walk(top, onerror=failed):
        for name in folders + names:
            full = Path(parent, name)
            relative = full.relative_to(root).as_posix()
            if name.startswith(".") or full.is_symlink():
                skipped.append(relative)
                continue
            if name in folders:
                continue
            try:
                info = full.lstat()
            except OSError as exc:
                problems.append(f"cannot read {validate.show(relative)}: {type(exc).__name__}")
                continue
            if not validate.path(relative):
                problems.append(f"name has control characters: {validate.show(relative)}")
            elif not stat.S_ISREG(info.st_mode):
                skipped.append(relative)
            else:
                found.append((relative, info))
        folders[:] = [name for name in folders
                      if not name.startswith(".") and not Path(parent, name).is_symlink()]
    return sorted(found, key=lambda item: item[0])


def fingerprint(root, relative, info, problems):
    """Return (sha256, bytes), or None if the file could not be read reliably."""
    try:
        digest, size = files.hash_file(root / relative)
        after = (root / relative).stat()
    except OSError as exc:
        problems.append(f"cannot read {validate.show(relative)}: {type(exc).__name__}")
        return None
    if (size, after.st_size, after.st_mtime_ns) != (info.st_size, info.st_size, info.st_mtime_ns):
        problems.append(f"changed while being read: {validate.show(relative)}")
        return None
    return digest, size


def scan(nas_root):
    root = Path(nas_root).resolve()
    if not (root / "inbox").is_dir():
        raise ScoutError("no inbox/ under MOB_NAS_ROOT (is the share mounted?)")
    skipped, problems, documents = [], [], []
    for relative, info in walk(root, "inbox", skipped, problems):
        result = fingerprint(root, relative, info, problems)
        if result is None:
            continue
        try:
            with open(root / relative, "rb") as handle:
                kind = file_type(handle.read(12))
        except OSError as exc:
            problems.append(f"cannot read {validate.show(relative)}: {type(exc).__name__}")
            continue
        documents.append({"source": relative, "sha256": result[0], "bytes": result[1],
                          "type": kind, "duplicate_of": None})

    archive = []
    if (root / "archive").exists():
        archive = walk(root, "archive", skipped, problems)
    # Files of different sizes cannot match, so most of the archive is never read.
    sizes = {doc["bytes"] for doc in documents}
    known = {}
    for relative, info in archive:
        if info.st_size in sizes:
            result = fingerprint(root, relative, info, problems)
            if result:
                known.setdefault(result[0], relative)
    for doc in documents:
        doc["duplicate_of"] = known.get(doc["sha256"])
        known.setdefault(doc["sha256"], doc["source"])
    return {
        "inbox_files": len(documents), "archive_files": len(archive),
        "duplicates": sum(doc["duplicate_of"] is not None for doc in documents),
        "documents": documents, "skipped": sorted(skipped), "problems": problems}


def main(args):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.parse_args(args)
    try:
        if not os.environ.get("MOB_NAS_ROOT"):
            raise ScoutError("MOB_NAS_ROOT is not set")
        result = scan(os.environ["MOB_NAS_ROOT"])
    except (ScoutError, OSError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
