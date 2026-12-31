"""The files skill: finds and reads files in the approved folders. It never changes them. No model is used here."""
import fnmatch
import os
import re
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent.parent / "policies" / "approved-folders.txt"
# Never shown, not even by name. Every hidden file and folder is skipped too, such as .env, .ssh, and .git.
PRIVATE = ("*password*", "*passwd*", "*secret*", "*credential*", "*token*", "*keychain*", "*.pem", "*.key", "*.p12", "*.pfx",
           "*.kdbx", "*.ppk", "*.asc", "*.gpg", "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*")
# Saved chats, records, and real documents, and folders with nothing useful in them.
SKIPPED = {"sessions", "threads", "reports", "inbox", "staging", "archive", "quarantine", "node_modules", "__pycache__", "venv"}
SECRET = re.compile(r"PRIVATE KEY|AKIA[0-9A-Z]{12}|gh[pousr]_\w{20}|github_pat_|sk-[\w-]{20}|xox[abprs]-|://[^/\s:@]+:[^/\s:@]+@"
                    r"|(?:password|passwd|passphrase|pwd|secret|token|api[_-]?key|access[_-]?key)[\"']?\s*[:=]\s*\S", re.IGNORECASE)
HIDDEN = "[hidden: this line looks like a secret]"
TEXT = {".md", ".txt", ".py", ".sh", ".zsh", ".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".conf", ".csv", ".html", ".css",
        ".js", ".ts", ".swift", ".tf", ".j2", ".service", ""}
MOST = 20_000           # characters; a longer file would not fit in the model's memory
BIGGEST = 500_000       # bytes; the words inside a bigger file are not searched
MOST_FILES = 5_000      # then it stops looking, and says so
SHOWN = 5
NAMED = 5               # a score that only a fitting file name can reach
INSIDE = re.compile(r"\b(?:mention\w*|contain\w*|talks? about|say\w* something about|with the words?)\b", re.IGNORECASE)
# Words in a question that say nothing about which file it is.
FILLER = set("""a about all an and any are at can could do does did document documents explain file files find folder folders for from
get give have hold how i in inside into is it its know last list located location look looking me mention mentioned mentions mentioning my named
of on one open or our please read reads repo say says saying search see show sum summarize summary tell that the their them there these
this to up us was we were what what's when where where's which who with word words would you your contain contains called name mac""".split())

TITLE = "Files"
CHECKS = ("find", "read")
LOOK_FIRST = False
ASKS = {"find": "search your files", "read": "read the file"}
WHY = "I don't know what's in them without looking"

# Wording for the Navigator.
MENU = """looks in the folders the user approved. find: says where a file is, or which files mention something.
  read: explains what one file says, when the user names the file or just asked where it is. It cannot change a file.
  Not for how mob-ops works, its roles, or its rules."""
HINT = "For files, pick find or read, not both."
TOPICS = "where a file is, which files mention something, or what a named file says"
OFFER = "find a file in your homelab folder, or explain what it says"


def folders():
    """The approved folders. One that is missing, or far too wide, stops the search."""
    found = []
    for line in LIST.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            folder = Path(line.strip()).expanduser().resolve()
            if folder in (Path.home().resolve(), *Path.home().resolve().parents) or not folder.is_dir():
                raise OSError(f"{line.strip()} on the approved folders list can't be used")
            found.append(folder)
    if not found:
        raise OSError("no folder is approved yet")
    return found


def private(name):
    return name.startswith(".") or any(fnmatch.fnmatch(name.lower(), pattern) for pattern in PRIVATE)


def allowed():
    """Yield (path, name to show) for every file it may see. Links are not followed, so nothing leads outside."""
    for folder in folders():
        for place, inside, names in os.walk(folder, followlinks=False):
            inside[:] = sorted(name for name in inside if not private(name) and name.lower() not in SKIPPED
                               and not os.path.islink(os.path.join(place, name)))
            for name in sorted(names):
                path = Path(place) / name
                if not private(name) and path.is_file() and not path.is_symlink():
                    yield path, str(path.relative_to(folder.parent))


def words(request):
    """What to search for: the words of the question that could be about a file."""
    skip = FILLER | {folder.name.lower() for folder in folders()}
    found = [word.strip("._-/") for word in re.findall(r"[\w./-]+", request.lower())]
    return [word for word in dict.fromkeys(found) if len(word) > 1 and word not in skip]


def text(path):
    """The text of a file, with secrets hidden. Empty if it is not a text file."""
    if path.suffix.lower() not in TEXT or path.stat().st_size > BIGGEST:
        return ""
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except (OSError, ValueError):
        return ""
    return "\n".join(HIDDEN if SECRET.search(line) else line for line in lines)


def score(name, wanted):
    """How well the name fits: the whole file name, then its words, then its folder."""
    file, parts = Path(name).name.lower(), re.split(r"[^a-z0-9]+", Path(name).stem.lower())
    folder, points = str(Path(name).parent).lower(), 0
    for word in wanted:
        points += 100 if word == file or ("/" in word and name.lower().endswith(word)) else \
            10 if word in parts or word == Path(name).stem.lower() else 5 if len(word) > 3 and word in file else \
            2 if len(word) > 3 and word in folder else 0
    return points


def search(request):
    """Return (what it searched for, the best files, True if it stopped early). Each has file, score, line, and text."""
    for word in re.findall(r"[\w.-]*\.\w+", request.lower()):
        if private(word):
            raise OSError(f"{word} is private, and I never look at files like that")
    wanted, found, looked = words(request), [], 0
    if not wanted:
        return [], [], False
    for path, name in allowed():
        looked += 1
        if looked > MOST_FILES:
            break
        points, where, line = score(name, wanted), 0, ""
        for number, row in enumerate(text(path).split("\n"), 1):
            hits = sum(word in row.lower() for word in wanted)
            if hits == len(wanted):
                points, where, line = points + 3, number, " ".join(row.split())[:120]
                break
        if points:
            found.append({"file": name, "score": points, "line": where, "text": line})
    if not INSIDE.search(request) and any(item["score"] >= NAMED for item in found):
        found = [item for item in found if item["score"] >= NAMED]     # The name fits, so skip files that only mention it.
    found.sort(key=lambda item: (-item["score"], len(item["file"]), item["file"]))
    return wanted, found[:SHOWN], looked > MOST_FILES


def open_file(name):
    """The text of one file that a search found. The same rules apply again, so no other name works."""
    for path, shown in allowed():
        if shown == name:
            found = text(path)
            if not found.strip():
                raise OSError(f"{name} is not a text file I can read")
            if len(found) > MOST:
                raise OSError(f"{name} is too long to explain in one go")
            return found
    raise OSError(f"{name} is not in an approved folder")
