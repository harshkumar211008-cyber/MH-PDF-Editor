"""Do one job on many files. Originals are never changed or replaced."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os

from convert import Cancelled, READABLE, export_word, to_pdf
from document import Document, PasswordRequired, open_pdf, write_copy

ACTIONS = [("pdf", "Turn into PDF"), ("lock", "Lock with a password"), ("unlock", "Remove a password"),
           ("docx", "Convert to Word"), ("jpg", "Convert to JPEG pictures")]
ENDING = {"pdf": "", "lock": " - locked", "unlock": " - unlocked", "docx": ""}


def free_path(folder, stem, suffix):
    path, number = Path(folder)/(stem+suffix), 2
    while path.exists():
        path, number = Path(folder)/f"{stem} ({number}){suffix}", number+1
    return path


def one(path, folder, action, password, temp, tick):
    path = Path(path)
    if path.suffix.casefold() not in READABLE:
        raise ValueError("This type of file isn’t supported.")
    if path.suffix.casefold() == ".pdf":
        if action == "pdf":
            return None, "Already a PDF"
        try:
            doc = open_pdf(path, password if action != "lock" else None)
        except PasswordRequired:
            raise ValueError("Already has a password" if action == "lock" else
                             "The password doesn’t match" if password else "Needs a password")
        if action == "unlock" and not doc.metadata.get("encryption"):
            doc.close()
            return None, "Has no password"
    elif action == "unlock":
        return None, "Not a PDF"
    else:
        doc = to_pdf(path, temp, tick)
    with doc:
        if action == "jpg":
            return Document(doc).export(folder, path.stem, list(range(len(doc))), "jpg", progress=lambda *_: tick()), ""
        target = free_path(folder, path.stem+ENDING[action], ".docx" if action == "docx" else ".pdf")
        if action == "docx":
            with TemporaryDirectory(dir=folder, prefix=".mh-word-") as work:
                made = Path(work)/"made.docx"
                if not export_word(doc, list(range(len(doc))), made, lambda *_: tick()):
                    raise Cancelled()
                os.replace(made, target)
        else:
            write_copy(doc, target, password if action == "lock" else None)
        return target, ""


def run(paths, folder, action, password, temp, tick=lambda: True, report=lambda number, name: None):
    """Process every file. Returns [(source, result or None, note)], and carries on after a failure."""
    results = []
    for number, path in enumerate(paths):
        report(number, Path(path).name)
        try:
            if not tick():
                raise Cancelled()
            made, note = one(path, folder, action, password or None, temp, tick)
            if made is None and not note:
                raise Cancelled()
            results.append((Path(path), made, note))
        except Cancelled:
            results += [(Path(p), None, "Cancelled") for p in paths[number:]]
            break
        except Exception as exc:
            results.append((Path(path), None, "Failed: "+(str(exc).splitlines() or [type(exc).__name__])[0]))
    return results
