"""Read aloud: the words in order, the Windows voice (silent in tests), and the bar in the window."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

import pymupdf as pdf

import speech
from test_easy import EasyTests, application


def wait_for(condition, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        QTest.qWait(30)
    return condition()


def sample(pages=("First page words", "Second page here"), scan_at=None):
    doc = pdf.open()
    for n, text in enumerate(pages):
        page = doc.new_page()
        if n != scan_at:
            page.insert_text((60, 100), text, fontsize=14)
            page.insert_text((60, 300), "Another paragraph", fontsize=14)
    return doc


class ScriptTests(unittest.TestCase):
    def test_words_in_order_with_their_places(self):
        with sample(scan_at=1) as doc:
            doc.new_page().insert_text((60, 100), "Third page", fontsize=14)
            script = speech.script(doc, 0)
            words = [script.text[s:].split()[0].strip(".") for s in script.starts]
            self.assertEqual(words, ["First", "page", "words", "Another", "paragraph", "Third", "page"])
            self.assertEqual([p for p, _ in script.places], [0, 0, 0, 0, 0, 2, 2])
            self.assertEqual(script.empty, [1])
            self.assertEqual(script.last, 2)
            # Paragraphs and pages are separated by a pause.
            self.assertIn("words.\n\nAnother", script.text)
            self.assertEqual(script.word_at(0), 0)
            self.assertEqual(script.word_at(script.starts[3] + 2), 3)
            self.assertTrue(script.places[0][1].contains(pdf.Point(70, 96)))

    def test_from_a_later_page(self):
        with sample() as doc:
            script = speech.script(doc, 1)
            self.assertTrue(script.text.startswith("Second page here"))
            self.assertEqual(script.places[0][0], 1)

    def test_turned_page_boxes_are_as_shown(self):
        with sample(pages=("Turned words",)) as doc:
            doc[0].set_rotation(90)
            box = speech.script(doc, 0).places[0][1]
            self.assertLessEqual(box.x1, doc[0].rect.width)
            self.assertGreater(box.height, box.width)

    def test_long_files_stop_at_a_page(self):
        with sample(pages=["word " * 50] * 5) as doc:
            script = speech.script(doc, 0, limit=400)
            self.assertLess(script.last, 4)
            self.assertEqual(script.places[-1][0], script.last)

    def test_hindi_is_noticed(self):
        self.assertTrue(speech.has_hindi("नमस्ते and hello"))
        self.assertFalse(speech.has_hindi("hello"))


class WindowsVoiceTests(unittest.TestCase):
    def run_voice(self, text, *args):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"words.txt"
            path.write_text(text, encoding="utf-8")
            return subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", *args],
                cwd=speech.WINRT.parent, env={**os.environ, "MH_SILENT":"1", "TEST_WORDS":str(path)},
                capture_output=True, encoding="utf-8", check=True, timeout=40,
                creationflags=subprocess.CREATE_NO_WINDOW).stdout

    def test_mixed_passages_match_original_text(self):
        text = "Hello 🙂 नमस्ते दुनिया 123 again हिन्दी"
        output = self.run_voice(text, "-Command",
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; . .\\passages.ps1; "
            "Get-Passages ([IO.File]::ReadAllText($env:TEST_WORDS)) | ConvertTo-Json")
        parts = json.loads(output.lstrip("\ufeff"))
        self.assertEqual([p["Language"] for p in parts], ["en", "hi", "en", "hi"])
        self.assertEqual("".join(p["Text"] for p in parts), text)
        for part in parts:
            self.assertTrue(text.encode("utf-16-le")[2*part["Offset"]:].decode("utf-16-le").startswith(part["Text"]))

    def test_muted_winrt_word_times_across_passages(self):
        output = self.run_voice("First word"+" "*650+"Last words", "-Command",
            "& .\\speak-winrt.ps1 -TextPath $env:TEST_WORDS -ControlPath ($env:TEST_WORDS+'.stop') "
            "-HindiLanguage en-US -Rate 3")
        self.assertEqual(output.splitlines(), ["voice en-US","at 0","at 6","at 660","at 665","done"])

    def test_missing_modern_voice_uses_desktop_reader(self):
        output = self.run_voice("Hello world", "-Command",
            "& .\\speak-winrt.ps1 -TextPath $env:TEST_WORDS -ControlPath ($env:TEST_WORDS+'.stop') "
            "-HindiLanguage xx-XX")
        self.assertIn("ready", output.splitlines())
        self.assertIn("at 6 ", output)
        self.assertIn("done", output)


class SpeakerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def test_hindi_request_uses_available_voice(self):
        speaker = speech.Speaker(silent=True)
        voices, ended, heard = [], [], []
        speaker.voice.connect(voices.append)
        speaker.said.connect(heard.append)
        speaker.finished.connect(lambda: ended.append(True))
        speaker.start("Hello नमस्ते world")
        self.assertIn(str(speech.WINRT), speaker.process.args)
        self.assertTrue(wait_for(lambda: ended, 35))
        self.assertTrue(voices)
        self.assertIn(0, heard)
        self.assertIn(13, heard)
        if voices[-1].startswith("hi"):
            self.assertIn(6, heard)

    def test_words_are_reported_and_it_finishes(self):
        speaker = speech.Speaker(silent=True)
        heard, ended = [], []
        speaker.said.connect(heard.append)
        speaker.finished.connect(lambda: ended.append(True))
        speaker.start("Good morning to you all")
        self.assertTrue(wait_for(lambda: ended))
        self.assertEqual(heard, [0, 5, 13, 16, 20])
        self.assertFalse(speaker.active)

    def test_stop(self):
        speaker = speech.Speaker(silent=True)
        heard, ended = [], []
        speaker.said.connect(heard.append)
        speaker.finished.connect(lambda: ended.append(True))
        speaker.start(" ".join(["word"] * 2000))
        self.assertTrue(wait_for(lambda: heard))
        speaker.stop()
        self.assertFalse(speaker.active)
        QTest.qWait(300)
        count = len(heard)
        QTest.qWait(700)
        self.assertEqual(len(heard), count)
        self.assertEqual(ended, [])


class ReadAloudWindowTests(EasyTests):
    def test_read_from_backward_selection_and_continue(self):
        self.open(pages=2)
        w = self.w
        self.drag((159, 95), (120, 95))
        self.assertEqual(w.canvas.picked_text(), "total amount")
        first_box = w.canvas.picked_words()[0][0]
        spoken = []
        bar = w.read_bar
        original = bar.on_said

        def observe(position):
            original(position)
            if w.canvas.said:
                spoken.append(w.canvas.said)

        bar.on_said = observe
        w.ribbon_bar.buttons("Read aloud")[0].click()
        self.assertTrue(wait_for(lambda: not bar.reading, 40))
        self.assertEqual(spoken[0], (0, first_box))
        self.assertEqual(spoken[-1][0], 1)
        self.assertIn("Finished reading", w.status.text())

    def test_selected_occurrence_on_later_page(self):
        self.open(pages=3, text="one two one")
        w = self.w
        w.go(1)
        w.canvas.words = (1, 2, 2)
        with patch.object(w.read_bar.speaker, "start") as start:
            w.read_aloud()
            self.assertTrue(start.call_args.args[0].startswith("one 2"))
            w.read_bar.on_said(0)
            self.assertEqual(w.canvas.said, (1, w.canvas.details(1)["words"][2][0]))
            w.read_bar.toggle_pause()
            w.read_bar.toggle_pause()
            self.assertTrue(start.call_args.args[0].startswith("one 2"))
            w.read_bar.stop()

    def test_no_selection_starts_at_current_page(self):
        self.open(pages=3)
        self.w.go(1)
        with patch.object(self.w.read_bar.speaker, "start") as start:
            self.w.read_aloud()
            self.assertTrue(start.call_args.args[0].startswith("Invoice total amount 2"))
            self.w.read_bar.stop()

    def test_thumbnails_follow_reading(self):
        self.open(pages=30)
        w = self.w
        pages = w.pages
        observed = []
        original = w.read_bar.on_said

        def observe(position):
            original(position)
            if w.canvas.said is None:
                return
            page = w.canvas.said[0]
            item = pages.item(page)
            visible = pages.viewport().rect().intersects(pages.visualItemRect(item))
            observed.append((page, w.doc.index, pages.currentRow(), item.isSelected(), visible))
            if len(observed) == 1:
                # Scroll away without changing the active page.
                pages.scrollToBottom()

        w.read_bar.on_said = observe
        w.read_aloud()
        self.assertTrue(wait_for(lambda: not w.read_bar.reading, 55))
        self.assertEqual(sorted({row[0] for row in observed}), list(range(30)))
        for page, index, row, selected, visible in observed:
            self.assertEqual((index, row, selected, visible), (page, page, True, True))

    def test_reads_every_page_and_marks_the_word(self):
        self.open(pages=2)
        pages = []
        original = self.w.read_bar.on_said
        self.w.read_bar.on_said = lambda at: (original(at), pages.append(self.w.canvas.said[0] if self.w.canvas.said else None))
        self.w.read_aloud()
        self.assertTrue(self.w.read_bar.isVisible())
        self.assertTrue(wait_for(lambda: not self.w.read_bar.reading, 40))
        self.assertIn(0, pages)
        self.assertIn(1, pages)
        self.assertEqual(self.w.doc.index, 1)
        self.assertIn("Finished reading", self.w.status.text())
        self.assertFalse(self.w.read_bar.isVisible())
        self.assertIsNone(self.w.canvas.said)

    def test_stop(self):
        self.open(pages=30)
        self.w.read_aloud()
        self.assertTrue(wait_for(lambda: self.w.canvas.said))
        self.w.read_aloud()
        self.assertFalse(self.w.read_bar.reading)
        self.assertFalse(self.w.read_bar.speaker.active)
        self.assertFalse(self.w.read_bar.isVisible())
        self.assertIsNone(self.w.canvas.said)

    def test_pause_button(self):
        self.open(pages=30)
        self.w.read_aloud()
        self.assertTrue(wait_for(lambda: self.w.canvas.said))
        self.w.read_bar.pause_button.click()
        bar = self.w.read_bar
        self.assertTrue(bar.paused)
        self.assertFalse(bar.speaker.active)
        word = bar.current
        self.assertEqual(self.w.read_bar.pause_button.text(), "Go on")
        self.assertIn("Paused on page", self.w.read_bar.status.text())
        QTest.qWait(300)    # Words already on their way must not undo that.
        self.assertIn("Paused on page", self.w.read_bar.status.text())
        self.assertEqual(bar.current, word)
        self.w.read_bar.pause_button.click()
        self.assertFalse(bar.paused)
        self.assertTrue(bar.speaker.active)
        self.assertEqual(bar.offset, bar.script.starts[word])
        self.assertEqual(bar.pause_button.text(), "Pause")
        self.w.read_bar.stop()

    def test_changing_the_file_stops_reading(self):
        self.open(pages=30)
        # Watch immediately after the real UI highlight slot. If the GUI was
        # busy, a polling interval can drain every word and the finish event.
        observed = []
        def rotate_on_word(position):
            if not observed and self.w.canvas.said:
                observed.append((self.w.canvas.said,self.w.read_bar.reading))
                self.w.rotate()
        self.w.read_bar.speaker.said.connect(rotate_on_word,Qt.ConnectionType.QueuedConnection)
        self.w.read_aloud()
        self.assertTrue(wait_for(lambda: observed))
        self.assertTrue(observed[0][0])
        self.assertTrue(observed[0][1])
        self.assertFalse(self.w.read_bar.reading)
        self.assertIsNone(self.w.canvas.said)
        self.assertIn("Reading stopped", self.w.status.text())

    def test_speed_goes_on_from_the_same_word(self):
        self.open(pages=30)
        self.w.read_aloud()
        self.assertTrue(wait_for(lambda: (self.w.read_bar.current or 0) >= 2))
        word = self.w.read_bar.current
        self.w.read_bar.speed.setCurrentText("Fast")
        self.assertEqual(self.w.read_bar.offset, self.w.read_bar.script.starts[word])
        self.assertEqual(self.w.settings.value("readingSpeed"), "Fast")
        self.w.read_bar.stop()
        self.w.read_bar.speed.setCurrentText("Normal")

    def test_nothing_to_read(self):
        path = self.root / "scan.pdf"
        with pdf.open() as doc:
            doc.new_page()
            doc.save(path)
        self.assertTrue(self.w.open_path(path))
        self.w.read_aloud()
        self.assertFalse(self.w.read_bar.reading)
        self.assertIn("Read scans", self.w.status.text())

    def test_hindi_voice_and_missing_voice_messages(self):
        self.open()
        bar = self.w.read_bar
        with patch.object(bar.speaker, "start"):
            bar.begin()
            bar.script.text = "नमस्ते दुनिया"
            bar.on_voice("hi-IN")
            self.assertTrue(bar.reading)
            bar.on_voice("en-US")
            self.assertFalse(bar.reading)
            self.assertIn("Manage voices", self.w.status.text())
            bar.begin()
            bar.script.text = "Hello नमस्ते"
            bar.on_voice("en-US")
            self.assertTrue(bar.reading)
            bar.on_finished()
            self.assertIn("skipped", self.w.status.text())

    def test_on_the_ribbon(self):
        self.assertTrue(self.w.ribbon_bar.buttons("Read aloud"))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ReadAloudWindowTests):
        setattr(ReadAloudWindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
