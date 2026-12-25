"""Optional second OCR reading. Review marks stay out of the PDF."""
from collections import defaultdict
from unicodedata import normalize

import pymupdf as pdf
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QTreeWidget, QTreeWidgetItem

import reading
from widgets import button, hbox, label, vbox, INK, MUTED


def smaller(data, dpi, layer):
    with pdf.open("pdf", layer) as first:
        turn = reading.turn_of(first)
    image = QImage.fromData(reading.turned(data, turn) if turn else data)
    second = max(1, round(dpi * .70))
    scaled = image.scaledToWidth(max(1, round(image.width()*second/dpi)), Qt.TransformationMode.SmoothTransformation)
    return reading.png(scaled), second


def words(layer, area):
    with pdf.open("pdf", layer) as doc:
        page = doc[0]
        transform = page.rect.torect(area)
        return [(pdf.Rect(w[:4])*transform, normalize("NFC", w[4])) for w in page.get_text("words")]


def differences(first, second, area):
    """Compare by location so a skipped word does not shift the rest of a line."""
    other = words(second, area)
    bands = defaultdict(list)
    for i, (box, _) in enumerate(other):
        for band in range(int(box.y0//16), int(box.y1//16)+1):
            bands[band].append(i)
    for box, text in words(first, area):
        indices = {i for band in range(int(box.y0//16), int(box.y1//16)+1) for i in bands[band]}
        matches = []
        for i in sorted(indices):
            candidate, value = other[i]
            overlap = (box & candidate).get_area()
            if overlap and overlap >= .45 * min(box.get_area(), candidate.get_area()):
                matches.append(value)
        alternative = " ".join(matches)
        if text != alternative:
            yield box, text, alternative


class Review(QDialog):
    def __init__(self, window, flags):
        super().__init__(window)
        self.win, self.flags = window, flags
        self.setWindowTitle("Review uncertain words")
        self.resize(610, 490)
        col = vbox(self, (20, 18, 20, 16), 10)
        col.addWidget(label(f"Words to check ({len(flags)})", 20, INK, 600))
        tip = label("Compare each result with the scan below. The first reading stays in the PDF. "
                    "Both readings can be wrong. Use Edit text on the page to correct a word.", 13, MUTED)
        tip.setWordWrap(True)
        col.addWidget(tip)
        self.listing = QTreeWidget()
        self.listing.setRootIsDecorated(False)
        self.listing.setHeaderLabels(["Page", "First reading", "Second reading"])
        self.listing.setColumnWidth(0, 65)
        self.listing.setColumnWidth(1, 220)
        for page, box, first, second in flags:
            QTreeWidgetItem(self.listing, [str(page+1), first, second or "No match"])
        col.addWidget(self.listing, 1)
        self.preview = QLabel()
        self.preview.setFixedHeight(108)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setAccessibleName("Original scan with the word outlined")
        col.addWidget(self.preview)
        row = hbox(gap=8)
        row.addStretch()
        row.addWidget(button("Close", None, self.reject))
        row.addWidget(button("Go to word", None, self.accept, style="primary"))
        col.addLayout(row)
        self.listing.currentItemChanged.connect(self.show_word)
        self.listing.itemDoubleClicked.connect(lambda *_: self.accept())
        self.listing.setCurrentItem(self.listing.topLevelItem(0))

    def show_word(self, item, *_):
        if not item:
            return
        index = self.listing.indexOfTopLevelItem(item)
        number, box, _, _ = self.flags[index]
        self.win.go(number)
        self.win.canvas.review_word = number, box
        self.win.canvas.reveal(number, box)
        self.win.canvas.update()
        page = self.win.doc.pdf[number]
        clip = (box + (-55, -8, 55, 8)) & page.rect
        scale = min(5, 530/clip.width, 100/clip.height)
        pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=clip, annots=False)
        image = QPixmap.fromImage(QImage.fromData(pix.tobytes("png")))
        painter = QPainter(image)
        painter.setPen(QPen(QColor("#dd6400"), 2))
        painter.drawRect(QRectF(box.x0*scale-pix.x, box.y0*scale-pix.y, box.width*scale, box.height*scale))
        painter.end()
        self.preview.setPixmap(image)
