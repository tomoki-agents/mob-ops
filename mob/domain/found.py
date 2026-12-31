"""How search results are shown, and which file to open. Code writes this, so no file name can be made up."""


def best(files):
    """The one file that clearly fits best, or None if the user should choose."""
    if not files or files[0]["score"] < 5:
        return None
    return files[0]["file"] if len(files) == 1 or files[0]["score"] > files[1]["score"] else None


def show(wanted, files, stopped):
    if not wanted:
        return ["Which file do you mean? A word from its name or its text is enough."]
    if not files:
        lines = [f"I found nothing about \"{' '.join(wanted)}\" in the approved folders."]
    else:
        lines = ["I found one file:" if len(files) == 1 else "I found these files, best match first:", ""]
        lines += [f"- {item['file']}" + (f" (line {item['line']}: {item['text']})" if item["line"] else "") for item in files]
    return lines + (["", "There were too many files to look at all of them."] if stopped else [])
