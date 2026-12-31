"""The one folder the Driver may write to. It can make a new file there, and nothing else: no edits, no deletes."""
import os
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent.parent / "policies" / "write-folder.txt"


def folder():
    """The approved folder, as the user wrote it."""
    lines = [line.strip() for line in LIST.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    if len(lines) != 1:
        raise OSError("policies/write-folder.txt must name exactly one folder")
    return Path(lines[0]).expanduser()


def look(name):
    """The facts the safety gate decides from. Links are followed first, so a link can't lead somewhere else."""
    place = folder()
    target = place / name
    real = place.parent.resolve() / place.name
    inside = place.is_absolute() and place.parent.is_dir() and not place.is_symlink() and \
        (place.is_dir() or not place.exists()) and Path(os.path.abspath(target)).parent.resolve() == real and \
        real not in (Path.home().resolve(), *Path.home().resolve().parents)
    return {"inside": inside, "exists": os.path.lexists(target), "new_folder": not place.exists(),
            "public": any((above / ".git").exists() for above in (real, *real.parents)),
            "place": f"{place.parent.name}/{place.name}/{name}"}


def write(name, text):
    """Make one new file, then return what is really in it."""
    place = folder()
    place.mkdir(exist_ok=True)
    target = place / name
    with open(target, "x", encoding="utf-8") as handle:     # "x" refuses to overwrite, and never follows a link.
        handle.write(text)
    return target.read_text(encoding="utf-8")
