"""Read a PDF aloud with a Windows voice, and know which word is being spoken."""
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import uuid

import pymupdf as pdf
from PySide6.QtCore import QObject, Signal

SCRIPT = Path(__file__).resolve().parent/"assets"/"speak.ps1"
WINRT = SCRIPT.with_name("speak-winrt.ps1")
SPEEDS = {"Slow": -3, "Normal": 0, "Fast": 3, "Faster": 5}
LIMIT = 250_000          # About three hours of speech; reading stops at a page boundary after this.
DEVANAGARI = re.compile(r"[\u0900-\u097F]")


@dataclass
class Script:
    """The words to say, and where each one is on the pages."""
    text: str
    starts: list        # Position of each word in the text.
    places: list        # (page number, box on the page as shown) for each word.
    empty: list         # Pages from the first page on that have no words to read.
    last: int           # The last page included.

    def word_at(self, position):
        """The word being said at a position in the text, or None before the first word."""
        i = bisect_right(self.starts, position) - 1
        return i if i >= 0 else None


def script(doc, first, limit=LIMIT, *, first_word=0):
    parts, starts, places, empty, length = [], [], [], [], 0
    last = first
    for number in range(first, len(doc)):
        if length > limit:
            break
        page = doc[number]
        words = page.get_text("words")
        if number == first and first_word:
            # Match Canvas.details ordering, including repeated words.
            words.sort(key=lambda w: w[5:8])
            words = words[first_word:]
        last = number
        if not words:
            empty.append(number)
            continue
        line = None
        for x0, y0, x1, y1, word, block, row, _ in words:
            if not parts:
                gap = ""
            elif line == (block, row):
                gap = " "
            elif line is not None and line[0] == block:
                gap = "\n"
            else:
                # A new paragraph or page: a short pause, as after a full stop.
                gap = "\n\n" if parts[-1][-1:] in ".!?:;।" else ".\n\n"
            parts.append(gap)
            length += len(gap)
            starts.append(length)
            places.append((number, (pdf.Rect(x0, y0, x1, y1) * page.rotation_matrix).normalize()))
            parts.append(word)
            length += len(word)
            line = (block, row)
    return Script("".join(parts), starts, places, empty, last)


def has_hindi(text):
    return bool(DEVANAGARI.search(text))


class Speaker(QObject):
    """One reading at a time, in a hidden PowerShell process using the Windows voice."""
    said = Signal(int)          # Position in the text of the word now spoken.
    voice = Signal(str)         # The voice's language, such as en-US.
    finished = Signal()
    failed = Signal(str)

    def __init__(self, silent=False):
        super().__init__()
        self.silent = silent
        self.process = None
        self.control = None

    @property
    def active(self):
        return self.process is not None and self.process.poll() is None

    def start(self, text, rate=0):
        self.stop()
        folder = Path(tempfile.gettempdir())/"Speech"
        folder.mkdir(parents=True, exist_ok=True)
        key = uuid.uuid4().hex[:10]
        source, self.control = folder/f"{key}.txt", folder/f"{key}.control"
        source.write_text(text, encoding="utf-8")
        env = None
        if self.silent:
            import os
            env = {**os.environ, "MH_SILENT": "1"}
        self.process = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(WINRT if has_hindi(text) else SCRIPT),
             "-TextPath", str(source), "-ControlPath", str(self.control), "-Rate", str(rate)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
            encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self.listen, args=(self.process, source, self.control, text), daemon=True).start()

    def listen(self, process, source, control, text):
        # Windows reports UTF-16 units, while Script.starts counts Unicode characters.
        pairs = [i + n + 1 for n, i in enumerate(i for i, c in enumerate(text) if ord(c) > 0xffff)]
        done = False
        for line in process.stdout:
            word = line.split()
            if not word or process is not self.process:
                continue
            if word[0] == "at" and len(word) > 1:
                position = int(word[1])
                self.said.emit(position - bisect_right(pairs, position))
            elif word[0] == "voice" and len(word) > 1:
                self.voice.emit(word[1])
            elif word[0] == "done":
                done = True
        problem = process.stderr.read().strip()
        process.wait()
        process.stdout.close()
        process.stderr.close()
        for path in (source, control):
            path.unlink(missing_ok=True)
        if process is not self.process:
            return
        if done or process.returncode == 0:
            self.finished.emit()
        else:
            self.failed.emit(problem.splitlines()[0] if problem else "The Windows voice could not start.")

    def tell(self, word):
        if self.control:
            self.control.write_text(word, encoding="utf-8")

    def stop(self):
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            self.tell("stop")
            try:
                process.wait(1.5)
            except subprocess.TimeoutExpired:
                process.kill()
