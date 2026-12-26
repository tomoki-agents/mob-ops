"""File helpers shared by the Scout, Driver, and Critic runners."""
import hashlib

import validate

CHUNK = 1024 * 1024


class PathDenied(Exception):
    """The path is malformed or resolves outside its allowed folder."""


def hash_file(file):
    digest, size = hashlib.sha256(), 0
    with open(file, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def inside(root, folder, relative):
    """Resolve symlinks and '..', then require the result to be under root/folder."""
    if not validate.path(relative) or not relative.startswith(folder + "/"):
        raise PathDenied(f"{validate.show(relative)} is not under {folder}/")
    resolved = (root / relative).resolve()
    if root / folder not in resolved.parents:
        raise PathDenied(f"{validate.show(relative)} is outside {folder}/")
    return resolved
