"""Everything the editor stores lives in one Data folder beside the application."""
from datetime import datetime
from pathlib import Path
import json
import os
import re
import shutil
import sys
import uuid

from PySide6.QtCore import QLockFile, QSettings

BACKUP_LIMIT = 40


def find_home(start):
    """The product folder is the nearest parent named 'MH PDF Editor'."""
    start = Path(start).resolve()
    for folder in (start, *start.parents):
        if folder.name.casefold() == "mh pdf editor":
            return folder
    return start


def writable(folder):
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".write-{uuid.uuid4().hex}"
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def choose_root():
    override = os.environ.get("MH_PDF_DATA")
    if override:
        return Path(override)
    program = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
    root = find_home(program) / "Data"
    if writable(root):
        return root
    # Only an all-users installation in a read-only folder needs this.
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MH PDF Editor"


class AppData:
    def __init__(self, root=None):
        self.root = Path(root) if root else choose_root()
        for name in ("Temp", "Backups", "Recovery", "Signatures"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self._settings = None

    def use_temp(self):
        """Keep temporary files, including MuPDF and Qt ones, in the Data folder."""
        import tempfile
        temp = str(self.root / "Temp")
        os.environ["TEMP"] = os.environ["TMP"] = temp
        tempfile.tempdir = temp

    @property
    def settings(self):
        if self._settings is None:
            path = self.root / "settings.ini"
            fresh = not path.exists()
            self._settings = QSettings(str(path), QSettings.Format.IniFormat)
            if fresh:
                old = QSettings("MH", "PDF Editor").value("recentDocuments")
                if old:
                    self._settings.setValue("recentDocuments", old)
                    self._settings.sync()
        return self._settings

    def backup(self, path):
        """Copy a file before it is overwritten for the first time in a session."""
        path = Path(path)
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        target = self.root / "Backups" / f"{path.stem} ({stamp}){path.suffix}"
        number = 2
        while target.exists():
            target = target.with_name(f"{path.stem} ({stamp}) {number}{path.suffix}")
            number += 1
        shutil.copy2(path, target)
        pattern = re.compile(r" \((\d{4}-\d\d-\d\d \d\d-\d\d-\d\d)\)( \d+)?\.pdf$", re.I)
        copies = [p for p in (self.root / "Backups").iterdir()
                  if pattern.search(p.name) and p != target]
        # The name holds the time it was made. copy2 keeps the original's older date.
        def made(p):
            match = pattern.search(p.name)
            return match[1], int(match[2] or 1)
        copies.sort(key=made, reverse=True)
        for old in copies[BACKUP_LIMIT-1:]:
            old.unlink(missing_ok=True)
        return target


class Recovery:
    """Unsaved work for one running window. A live lock marks work still in use."""
    def __init__(self, data):
        self.base = data.root / "Recovery"
        self.folder = self.base / uuid.uuid4().hex
        self.lock = None

    def start(self):
        if self.lock is None:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.lock = QLockFile(str(self.folder / "active.lock"))
            self.lock.setStaleLockTime(0)
            self.lock.tryLock(0)

    def write(self, key, data, details):
        self.start()
        for name, content in ((key + ".pdf", data),
                              (key + ".json", json.dumps(details).encode("utf-8"))):
            temp = self.folder / (name + ".tmp")
            temp.write_bytes(content)
            os.replace(temp, self.folder / name)

    def discard(self, key):
        for suffix in (".json", ".pdf"):
            (self.folder / (key + suffix)).unlink(missing_ok=True)

    def finish(self):
        if self.lock:
            self.lock.unlock()
            self.lock = None
            try:
                self.folder.rmdir()
            except OSError:
                pass

    def abandoned(self):
        """Return recoverable files from sessions that did not close normally."""
        found = []
        for folder in self.base.iterdir():
            if not folder.is_dir() or folder == self.folder:
                continue
            lock = QLockFile(str(folder / "active.lock"))
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                continue
            lock.unlock()
            for note in folder.glob("*.json"):
                try:
                    details = json.loads(note.read_text(encoding="utf-8"))
                    copy = note.with_suffix(".pdf")
                    if copy.stat().st_size and isinstance(details.get("name"), str):
                        found.append({**details, "file": copy})
                except (OSError, ValueError, AttributeError):
                    continue
        return sorted(found, key=lambda item: str(item.get("time")), reverse=True)

    @staticmethod
    def forget(item):
        copy = Path(item["file"])
        copy.unlink(missing_ok=True)
        copy.with_suffix(".json").unlink(missing_ok=True)
        try:
            copy.parent.rmdir()
        except OSError:
            pass
