"""Read aloud: the bar under the ribbon while the pages are read, and the word marked on the page."""
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QWidget

import speech
from widgets import INK, MUTED, button, hbox, icon, label
import theme


class ReadBar(QWidget):
    def __init__(self, window):
        super().__init__()
        self.win = window
        self.setObjectName("bar")
        row = hbox(self, (16, 5, 15, 6), 8)
        mark = QLabel()
        mark.setPixmap(icon("Volume2", theme.color("#c62828"), 18).pixmap(18, 18))
        row.addWidget(mark)
        self.status = label("", 13, INK, 500)
        self.status.setAccessibleName("Reading aloud")
        row.addWidget(self.status, 1)
        row.addWidget(label("Speed", 13, MUTED))
        self.speed = QComboBox()
        self.speed.addItems(list(speech.SPEEDS))
        self.speed.setAccessibleName("Reading speed")
        chosen = str(window.settings.value("readingSpeed", "Normal"))
        self.speed.setCurrentText(chosen if chosen in speech.SPEEDS else "Normal")
        self.speed.currentTextChanged.connect(self.change_speed)
        row.addWidget(self.speed)
        self.pause_button = button("Pause", "Pause", self.toggle_pause, "Pause, or go on reading", "outline")
        row.addWidget(self.pause_button)
        row.addWidget(button("Stop", "CircleStop", self.stop, "Stop reading", "outline"))
        testing = bool(QApplication.instance().property("testMode"))
        self.speaker = speech.Speaker(silent=testing)
        self.speaker.said.connect(self.on_said, Qt.ConnectionType.QueuedConnection)
        self.speaker.voice.connect(self.on_voice, Qt.ConnectionType.QueuedConnection)
        self.speaker.finished.connect(self.on_finished, Qt.ConnectionType.QueuedConnection)
        self.speaker.failed.connect(self.on_failed, Qt.ConnectionType.QueuedConnection)
        self.script = self.doc = None
        self.offset, self.current, self.rev = 0, None, None
        self.paused = False
        self.hide()

    @property
    def reading(self):
        return self.script is not None

    def begin(self):
        win = self.win
        if not win.doc or not win.canvas.finish_text():
            return
        self.stop()
        page, word = win.doc.index, 0
        if win.canvas.words:
            page, anchor, end = win.canvas.words
            word = min(anchor, end)
        script = speech.script(win.doc.pdf, page, first_word=word)
        if not script.starts:
            win.notice("There are no words to read on this page or after it. If the pages are scans, "
                       "use Convert > Read scans first.")
            return
        if win.canvas.words:
            win.canvas.choose()  # Hand highlighting over to the voice.
        self.script, self.doc, self.rev = script, win.doc, win.doc.rev
        self.missing_hindi = False
        self.status.setText("Starting the voice…")
        self.show()
        self.play(0)

    def play(self, word):
        self.current, self.paused = word, False
        self.offset = self.script.starts[word]
        self.speaker.start(self.script.text[self.offset:], speech.SPEEDS[self.speed.currentText()])
        self.show_pause(False)

    def on_said(self, position):
        if not self.reading or self.paused or self.win.doc is not self.doc:
            return
        word = self.script.word_at(position+self.offset)
        if word is None:
            return
        self.current = word
        page, box = self.script.places[word]
        canvas = self.win.canvas
        canvas.said = (page, box)
        if page != self.doc.index:
            self.win.go(page)
        pages = self.win.pages
        item = pages.item(page)
        if pages.currentRow() != page or not item.isSelected():
            with QSignalBlocker(pages):
                pages.setCurrentRow(page)
        if not pages.viewport().rect().contains(pages.visualItemRect(item)):
            pages.scrollToItem(item)
        canvas.reveal(page, box)
        canvas.update()
        self.status.setText(f"{'Paused on' if self.paused else 'Reading'} page {page+1} of {len(self.doc.pdf)}")

    def on_voice(self, culture):
        if self.reading and not culture.lower().startswith("hi") and speech.has_hindi(self.script.text[self.offset:]):
            self.missing_hindi = True
            message = "Hindi voice unavailable. Add Hindi in Windows Settings > Time & language > Speech > Manage voices."
            if not any(c.isascii() and c.isalpha() for c in self.script.text[self.offset:]):
                self.stop()
            else:
                message += " The current voice may skip Hindi words."
            self.win.notice(message)

    def on_finished(self):
        if not self.reading:
            return
        script, total = self.script, len(self.doc.pdf)
        self.clear()
        if self.missing_hindi:
            self.win.notice("Hindi words may have been skipped. Add Hindi in Windows Settings > Time & language > Speech > Manage voices.")
        elif script.last < total-1:
            self.win.notice(f"Read up to page {script.last+1}. Click Read aloud to go on from there.")
        else:
            self.win.notice("Finished reading.")

    def on_failed(self, problem):
        if self.reading:
            self.clear()
            self.win.notice(f"Read aloud could not start: {problem}")

    def show_pause(self, paused):
        self.pause_button.setText("Go on" if paused else "Pause")
        self.pause_button.setIcon(icon("Play" if paused else "Pause"))
        if paused and self.reading:
            self.status.setText(self.status.text().replace("Reading", "Paused on"))
        elif self.reading:
            self.status.setText(self.status.text().replace("Paused on", "Reading"))

    def toggle_pause(self):
        if not self.reading:
            return
        if self.paused:
            # Go on from the word that was being said, so it is heard whole.
            self.play(self.current)
        else:
            # Stopping the voice and starting it again is certain; pausing the Windows voice is not.
            self.paused = True
            self.speaker.stop()
            self.show_pause(True)

    def change_speed(self, name):
        self.win.settings.setValue("readingSpeed", name)
        if self.reading and self.current is not None and not self.paused:
            self.play(self.current)

    def check(self):
        """Stop when the file is changed or another one is shown: the words would be in the wrong places."""
        if self.reading and (self.win.doc is not self.doc or self.doc.rev != self.rev):
            self.stop()
            self.win.notice("Reading stopped because the file changed.")

    def stop(self):
        self.speaker.stop()
        self.clear()

    def clear(self):
        self.script = self.doc = None
        self.current, self.paused = None, False
        self.show_pause(False)
        if getattr(self.win.canvas, "said", None):
            self.win.canvas.said = None
            self.win.canvas.update()
        self.hide()
