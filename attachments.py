"""Files carried inside a PDF: in its file list, or as paper-clip marks on its pages."""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re

import pymupdf as pdf

LIMIT = 200 * 1024**2
# Programs and scripts are never opened from a PDF; they can only be saved.
RISKY = {".exe", ".com", ".scr", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
         ".wsh", ".hta", ".msi", ".msp", ".lnk", ".jar", ".dll", ".cpl", ".reg", ".pif", ".url", ".appx",
         ".msix", ".application", ".gadget", ".inf", ".sys", ".py", ".pyw", ".iso", ".img", ".vhd", ".vhdx",
         ".docm", ".xlsm", ".pptm", ".chm", ".scf", ".settingcontent-ms"}


@dataclass(frozen=True)
class Attached:
    name: str           # The file name shown and used when saving.
    size: int
    page: int | None    # None for the file list, else the page of the paper-clip mark.
    key: object         # The name in the file list, or the mark's xref.
    description: str = ""


def clean(name):
    """A file name safe to write on Windows, from whatever the PDF says."""
    name = PureWindowsPath(str(name or "").replace("/", "\\")).name
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:180] or "attached file"


def listed(doc):
    files = []
    for key in doc.embfile_names():
        info = doc.embfile_info(key)
        files.append(Attached(clean(info.get("ufilename") or info.get("filename") or key),
                              int(info.get("size") or info.get("length") or 0), None, key, info.get("description") or ""))
    for number, page in enumerate(doc):
        for mark in page.annots(types=[pdf.PDF_ANNOT_FILE_ATTACHMENT]):
            info = mark.file_info
            files.append(Attached(clean(info.get("filename")), int(info.get("size") or info.get("length") or 0),
                                  number, mark.xref, info.get("description") or ""))
    return files


def mark(doc, item):
    page = doc[item.page]
    for found in page.annots(types=[pdf.PDF_ANNOT_FILE_ATTACHMENT]):
        if found.xref == item.key:
            found.page = page    # The mark needs its page alive.
            return found
    raise ValueError("This attached file is no longer in the PDF.")


def content(doc, item):
    return doc.embfile_get(item.key) if item.page is None else mark(doc, item).get_file()


def free_key(doc, name):
    used = set(doc.embfile_names())
    stem, suffix = Path(name).stem, Path(name).suffix
    key, number = name, 2
    while key in used:
        key, number = f"{stem} ({number}){suffix}", number+1
    return key


def add(doc, name, data, description=""):
    """Put a file in the PDF's file list. Returns the name it is listed under."""
    if len(data) > LIMIT:
        raise ValueError("Files over 200 MB can't be attached.")
    key = free_key(doc, clean(name))
    doc.embfile_add(key, data, filename=key, ufilename=key, desc=description)
    return key


def remove(doc, item):
    if item.page is None:
        doc.embfile_del(item.key)
    else:
        doc[item.page].delete_annot(mark(doc, item))


def risky(name):
    return Path(name).suffix.casefold() in RISKY or not Path(name).suffix


def size_text(size):
    if size < 1024:
        return f"{size} bytes" if size != 1 else "1 byte"
    for unit in ("KB", "MB", "GB"):
        size /= 1024
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if size >= 10 else f"{size:.1f} {unit}"
