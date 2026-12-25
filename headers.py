"""Headers and footers that can be changed or removed later."""
from datetime import date
from html import escape
from pathlib import Path
import json
import re

import pymupdf as pdf
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QGridLayout, QLineEdit, QMessageBox, QSpinBox, QWidget

import joined
import paragraphs
import theme
from document import page_range
from widgets import INK, MUTED, Swatch, button, hbox, label, rgb, rule, vbox

KEY, MARK = "MHHeaderFooter", "MHHeaderFooterPart"
SLOTS = ("top left", "top center", "top right", "bottom left", "bottom center", "bottom right")
BLOCK = re.compile(rb"/Artifact\s*<<[^<>]*?/MHPart\b[^<>]*>>\s*BDC(?:(?!\bBDC\b|\bBMC\b).)*?\bEMC\b", re.S)
DEFAULT = {"texts": {"bottom center": "Page [page] of [pages]"}, "family": "Helvetica", "size": 10, "color": [.25, .3, .3],
           "margin": 10, "line": False, "pages": "", "skip": False, "first": 1}


def saved(doc):
    """The header and footer added earlier with this app, or None."""
    kind, value = doc.xref_get_key(doc.pdf_catalog(), KEY)
    try:
        return {**DEFAULT, **json.loads(value)} if kind == "string" else None
    except ValueError:
        return None


def fill(text, number, total, name, today=None):
    today = today or date.today()
    for token, value in (("[page]", number), ("[pages]", total), ("[date]", f"{today.day} {today:%B %Y}"), ("[file]", name)):
        text = text.replace(token, str(value))
    return text


def remove(doc):
    """Take out the header and footer. Returns False when some of it could not be found any more."""
    clean = True
    for number in range(len(doc)):
        page = doc[number]
        contents = page.get_contents()
        kept = [x for x in contents if doc.xref_get_key(x, MARK)[0] == "null"]
        if len(kept) < len(contents):
            doc.xref_set_key(page.xref, "Contents", "["+" ".join(f"{x} 0 R" for x in kept)+"]")
            continue
        for x in contents:
            # A later text edit can merge the page into one piece.
            data = doc.xref_stream(x) or b""
            if b"MHPart" in data:
                less = BLOCK.sub(b"", data)
                clean &= b"MHPart" not in less
                doc.update_stream(x, less)
    doc.xref_set_key(doc.pdf_catalog(), KEY, "null")
    doc._reset_page_refs()
    return clean


def add(doc, settings, name, only=None):
    """Write the header and footer on the chosen pages."""
    texts = {slot: text.strip() for slot, text in settings["texts"].items() if text.strip()}
    pages = page_range(settings["pages"], len(doc)) if settings["pages"].strip() else range(len(doc))
    if settings["skip"]:
        pages = [n for n in pages if n != 0]
    total, cache, size = settings["first"]+len(doc)-1, {}, settings["size"]
    style = {"font": "", "flags": 0, "bold": False, "italic": False, "restyled": False, "family": settings["family"], "size": size}
    r, g, b = (round(c*255) for c in settings["color"])
    ink = r << 16 | g << 8 | b
    letters = "".join(texts.values())
    edge = settings["margin"]*72/25.4
    for number in pages:
        if only is not None and number != only:
            continue
        doc[number].wrap_contents()
        page = doc[number]
        before = page.get_contents()
        width, height = page.rect.width, page.rect.height
        parts, shaped = [], []
        for slot, text in texts.items():
            text = fill(text, settings["first"]+number, total, name)
            side, place = slot.split()
            y = edge+size*.8 if side == "top" else height-edge-size*.2
            if paragraphs.SHAPED.search(text):
                shaped.append((side, place, y, text))
                continue
            face = paragraphs.choose_face(doc, page, style, text+letters if letters.isascii() and text.isascii() else text, cache)
            long = face.length(text, size)
            x = {"left": edge, "center": (width-long)/2, "right": width-edge-long}[place]
            parts.append((x, y, text, face, size, ink))
        paragraphs.draw(page, parts)
        for side, place, y, text in shaped:
            area = pdf.Rect(edge, y-size*1.1, width-edge, y+size*.6)*page.derotation_matrix
            css = f"body{{margin:0;font-family:sans-serif;font-size:{size}px;line-height:1.25;color:#{ink:06x};text-align:{place}}}"
            joined.insert(page, area.normalize(), escape(text), text, css=css, rotate=page.rotation)
        if settings["line"]:
            back = page.derotation_matrix
            for side, y in (("top", edge+size*1.35), ("bottom", height-edge-size*1.35)):
                if any(slot.startswith(side) for slot in texts):
                    page.draw_line(pdf.Point(edge, y)*back, pdf.Point(width-edge, y)*back, color=settings["color"], width=.6)
        page = doc[number]
        new = [x for x in page.get_contents() if x not in before]
        if not new:
            continue
        data = b"\n".join(doc.xref_stream(x) for x in new)
        mark = doc.get_new_xref()
        doc.update_object(mark, f"<</{MARK} true>>")
        doc.update_stream(mark, b"/Artifact <</Type/Pagination/MHPart true>> BDC\nq\n"+data+b"\nQ\nEMC\n", new=True)
        doc.xref_set_key(page.xref, "Contents", "["+" ".join(f"{x} 0 R" for x in [x for x in page.get_contents() if x in before]+[mark])+"]")
    doc._reset_page_refs()


def apply(doc, settings, name):
    if not any(text.strip() for text in settings["texts"].values()):
        raise ValueError("Type a header or footer first.")
    if saved(doc):
        remove(doc)
    add(doc, settings, name)
    doc.xref_set_key(doc.pdf_catalog(), KEY, pdf.get_pdf_str(json.dumps(settings)))


class Paper(QWidget):
    """The current page with the header and footer on it."""
    def __init__(self):
        super().__init__()
        self.image = None
        self.setMinimumSize(300, 400)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.color("#e6e6e6")))
        if self.image:
            size = self.image.size()/self.image.devicePixelRatio()
            x, y = (self.width()-size.width())//2, (self.height()-size.height())//2
            p.fillRect(x-1, y-1, size.width()+2, size.height()+2, QColor(0, 0, 0, 40))
            p.drawImage(x, y, self.image)
        p.end()


class HeaderDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win, self.doc = window, window.doc.pdf
        self.old = saved(self.doc)
        self.wants_removal = False
        start = self.old or DEFAULT
        self.setWindowTitle("Header and footer")
        self.resize(980, 640)
        outer = hbox(self, (0, 0, 0, 0), 0)
        self.paper = Paper()
        outer.addWidget(self.paper, 1)
        side = QWidget()
        side.setFixedWidth(520)
        outer.addWidget(side)
        col = vbox(side, (22, 18, 22, 16), 12)
        col.addWidget(label("Header and footer", 21, INK, 600))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        self.fields = {}
        for n, place in enumerate(("Left", "Center", "Right")):
            grid.addWidget(label(place, 12, MUTED), 0, n+1)
        for row, (side_name, title) in enumerate((("top", "Header"), ("bottom", "Footer")), 1):
            grid.addWidget(label(title, 13, INK, 600), row, 0)
            for n, place in enumerate(("left", "center", "right")):
                field = QLineEdit(start["texts"].get(f"{side_name} {place}", ""))
                field.setAccessibleName(f"{title}, {place}")
                field.setMinimumHeight(33)
                field.setCursorPosition(0)
                field.textChanged.connect(self.changed)
                field.installEventFilter(self)
                self.fields[f"{side_name} {place}"] = field
                grid.addWidget(field, row, n+1)
        col.addLayout(grid)
        self.active = self.fields["bottom center"]
        row = hbox(gap=6)
        row.addWidget(label("Insert", 13, MUTED))
        for title, token in (("Page number", "[page]"), ("Total pages", "[pages]"), ("Date", "[date]"), ("File name", "[file]")):
            item = button(title, None, lambda _=False, t=token: self.insert(t), f"Put the {title.lower()} where the cursor is", "outline")
            item.setAutoDefault(False)
            row.addWidget(item)
        row.addStretch()
        col.addLayout(row)
        col.addWidget(rule())
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(9)
        col.addLayout(form)
        self.family = QComboBox()
        for title, key in (("Sans serif", "Helvetica"), ("Serif", "Times"), ("Typewriter", "Courier")):
            self.family.addItem(title, key)
        self.family.setCurrentIndex(max(0, self.family.findData(start["family"])))
        self.size = self.number(5, 40, start["size"], " pt")
        self.swatch = Swatch("#"+"".join(f"{round(c*255):02x}" for c in start["color"]))
        row = hbox(gap=8)
        self.family.setMinimumHeight(33)
        row.addWidget(self.family, 1)
        row.addWidget(self.size)
        row.addWidget(self.swatch)
        form.addRow("Text", row)
        self.margin = self.number(3, 60, start["margin"], " mm")
        form.addRow("From the edge", self.margin)
        self.pages = QLineEdit(start["pages"])
        self.pages.setPlaceholderText("All pages, or for example 2-5, 8")
        self.pages.setMinimumHeight(33)
        form.addRow("Pages", self.pages)
        self.first = self.number(0, 99999, start["first"])
        form.addRow("First page is number", self.first)
        self.skip = QCheckBox("Leave out the first page")
        self.skip.setChecked(start["skip"])
        self.line = QCheckBox("Thin line next to the text")
        self.line.setChecked(start["line"])
        form.addRow("", self.skip)
        form.addRow("", self.line)
        self.family.currentIndexChanged.connect(self.changed)
        self.pages.textChanged.connect(self.changed)
        self.swatch.picked.connect(self.changed)
        for box in (self.skip, self.line):
            box.toggled.connect(self.changed)
        self.note = label("", 13, MUTED)
        self.note.setWordWrap(True)
        col.addWidget(self.note)
        col.addStretch()
        row = hbox(gap=8)
        if self.old:
            row.addWidget(button("Remove", "Trash2", self.drop, "Take out the header and footer added earlier"))
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.ok = button("Update" if self.old else "Add", "Check", self.accept, style="primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        col.addLayout(row)
        self.timer = QTimer(self, interval=140, singleShot=True)
        self.timer.timeout.connect(self.refresh)
        # The preview works on a copy of the page, without the earlier header.
        self.copy = pdf.open()
        self.index = window.doc.index
        self.copy.insert_pdf(self.doc, from_page=self.index, to_page=self.index, links=False)
        remove(self.copy)
        self.plain = self.copy.tobytes()
        self.copy.close()
        self.timer.start()

    def number(self, low, high, value, suffix=""):
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(round(value))
        box.setSuffix(suffix)
        box.setMinimumHeight(33)
        box.valueChanged.connect(self.changed)
        return box

    def eventFilter(self, item, e):
        if e.type() == e.Type.FocusIn and item in self.fields.values():
            self.active = item
        return super().eventFilter(item, e)

    def insert(self, token):
        self.active.insert(token)
        self.active.setFocus()

    def settings(self):
        return {"texts": {slot: field.text().strip() for slot, field in self.fields.items() if field.text().strip()},
                "family": self.family.currentData(), "size": self.size.value(), "color": list(rgb(self.swatch.color)), "margin": self.margin.value(),
                "line": self.line.isChecked(), "pages": self.pages.text().strip(), "skip": self.skip.isChecked(), "first": self.first.value()}

    def changed(self, *_):
        if hasattr(self, "timer"):
            self.timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.changed()

    def refresh(self):
        settings, note = self.settings(), ""
        try:
            count = len(self.doc)
            chosen = page_range(settings["pages"], count) if settings["pages"] else range(count)
            shown = self.index in chosen and not (settings["skip"] and self.index == 0)
            if not settings["texts"]:
                note = "Type in a box above, or insert a page number, date or file name."
            elif not shown:
                note = f"Page {self.index+1} is not one of the chosen pages."
            with pdf.open("pdf", self.plain) as copy:
                if shown and settings["texts"]:
                    filled = {slot: fill(text, settings["first"]+self.index, settings["first"]+count-1, self.name()) for slot, text in settings["texts"].items()}
                    add(copy, {**settings, "texts": filled, "pages": "", "skip": False}, self.name())
                page, ratio = copy[0], self.devicePixelRatioF()
                zoom = min((self.paper.width()-36)/page.rect.width, (self.paper.height()-36)/page.rect.height)*ratio
                pix = page.get_pixmap(matrix=pdf.Matrix(zoom, zoom), alpha=False)
                image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
                image.setDevicePixelRatio(ratio)
                self.paper.image = image
            self.ok.setEnabled(bool(settings["texts"]))
        except ValueError as exc:
            note = str(exc)
            self.ok.setEnabled(False)
        self.note.setText(note)
        self.paper.update()

    def name(self):
        return Path(self.win.path).stem

    def drop(self):
        self.wants_removal = True
        super().accept()

    def accept(self):
        self.refresh()
        if self.ok.isEnabled():
            super().accept()


def run(window):
    dialog = HeaderDialog(window)
    doc = window.doc
    while dialog.exec():
        if dialog.wants_removal:
            clean = []
            if window.change(lambda: clean.append(remove(doc.pdf)), True):
                if clean[0]:
                    window.notice("Header and footer removed. Press Ctrl+Z to undo.")
                else:
                    QMessageBox.information(window, "Header and footer", "Some of it was changed by a later edit and is still on the page. Remove it with Edit text.")
            break
        settings = dialog.settings()
        if window.change(lambda: apply(doc.pdf, settings, dialog.name()), True):
            window.notice("Header and footer updated." if dialog.old else "Header and footer added. Choose the same tool to change or remove them.")
            break
    dialog.deleteLater()

