"""A watermark of words or a picture that can be changed or removed later.

Words are drawn as shapes, so they never get in the way of editing, finding or copying the page's own text.
"""
from html import escape
from math import atan2, cos, degrees, radians, sin
import json
import re

import pymupdf as pdf
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QFormLayout, QLineEdit, QMessageBox, QSlider, QWidget

from document import page_range
from headers import Paper
from widgets import INK, MUTED, Swatch, button, hbox, label, png_bytes, rgb, vbox

KEY, PICTURE, MARK = "MHWatermark", "MHWatermarkPicture", "MHWatermarkPart"
BLOCK = re.compile(rb"/Artifact\s*<<[^<>]*?/MHWater\b[^<>]*>>\s*BDC(?:(?!\bBDC\b|\bBMC\b).)*?\bEMC\b", re.S)
LAYOUTS = ("Diagonal", "Straight across", "Repeated")
PRESETS = ("CONFIDENTIAL", "DRAFT", "COPY", "SAMPLE", "PAID", "DO NOT COPY", "गोपनीय")
DEFAULT = {"text": "CONFIDENTIAL", "color": [.77, .18, .25], "opacity": 18, "size": 70, "layout": "Diagonal", "behind": False, "pages": ""}


def saved(doc):
    kind, value = doc.xref_get_key(doc.pdf_catalog(), KEY)
    try:
        return {**DEFAULT, **json.loads(value)} if kind == "string" else None
    except ValueError:
        return None


def saved_picture(doc):
    kind, value = doc.xref_get_key(doc.pdf_catalog(), PICTURE)
    return doc.xref_stream(int(value.split()[0])) if kind == "xref" else None


def words(text, color):
    """The words as shapes on a page that fits them closely."""
    with pdf.open() as draft:
        page = draft.new_page(width=4000, height=400)
        css = f"body{{margin:0;font-family:sans-serif;font-weight:bold;font-size:100px;line-height:1.3;white-space:nowrap;color:#{''.join(f'{round(c*255):02x}' for c in color)}}}"
        if page.insert_htmlbox(page.rect+(20, 20, -20, -20), escape(text), css=css)[0] < 0:
            raise ValueError("This watermark is too long. Use fewer words.")
        box = pdf.Rect()
        for drawing in page.get_bboxlog():
            if "text" in drawing[0]:
                box |= pdf.Rect(drawing[1])
        if box.is_empty:
            raise ValueError("Type the words of the watermark first.")
        shapes = pdf.open("pdf", pdf.open("svg", page.get_svg_image(text_as_path=True).encode()).convert_to_pdf())
    page = shapes[0]
    # Trim to the ink itself, so that the words sit exactly in the middle.
    pix = page.get_pixmap(dpi=36, colorspace=pdf.csGRAY)
    rows = [n for n in range(pix.height) if min(pix.samples[n*pix.stride:n*pix.stride+pix.width]) < 250]
    columns = [n for n in range(pix.width) if min(pix.samples[n::pix.stride]) < 250]
    if not rows or not columns:
        raise ValueError("These words can’t be drawn. Try other letters or a darker color.")
    page.set_cropbox(pdf.Rect(columns[0]*2-3, rows[0]*2-3, columns[-1]*2+5, rows[-1]*2+5) & page.rect)
    return shapes


def motif(settings, picture=None):
    """One copy of the watermark with its transparency."""
    if settings.get("text"):
        source = words(settings["text"], settings["color"])
    else:
        if not picture:
            raise ValueError("Choose a picture first.")
        source = pdf.open()
        shape = pdf.Pixmap(picture)
        page = source.new_page(width=1000, height=1000*shape.height/shape.width)
        page.insert_image(page.rect, stream=picture)
    result = pdf.open()
    size = source[0].rect
    page = result.new_page(width=size.width, height=size.height)
    page.show_pdf_page(page.rect, source, 0)
    source.close()
    page = result[0]
    alpha = settings["opacity"]/100
    kind, value = result.xref_get_key(page.xref, "Resources")
    owner, path = (int(value.split()[0]), "ExtGState") if kind == "xref" else (page.xref, "Resources/ExtGState")
    result.xref_set_key(owner, path, f"<</MHfade<</ca {alpha:.2f}/CA {alpha:.2f}>>>>")
    stream = result.get_new_xref()
    data = page.read_contents()
    result.update_object(stream, "<<>>")
    result.update_stream(stream, b"q /MHfade gs\n"+data+b"\nQ")
    page.set_contents(stream)
    return result


def sheet(mark, width, height, settings):
    """A whole page with the watermark on it, once or many times."""
    result = pdf.open()
    page = result.new_page(width=width, height=height)
    shape = mark[0].rect
    many = settings["layout"] == "Repeated"
    # Long words follow the diagonal of the page. A logo only leans a little.
    lean = {"Diagonal": degrees(atan2(height, width)) if settings.get("text") else 30, "Straight across": 0, "Repeated": 30}[settings["layout"]]
    turn = radians(lean)
    span = lambda w, h: (w*abs(cos(turn))+h*abs(sin(turn)), w*abs(sin(turn))+h*abs(cos(turn)))
    # The largest size that still fits the page at this angle.
    across, down = span(shape.width, shape.height)
    zoom = min(width/across, height/down)*settings["size"]/100*(.34 if many else .96)
    w, h = span(shape.width*zoom, shape.height*zoom)
    if many:
        gap = 1.25
        columns, rows = min(12, int(width/(w*gap))+2), min(20, int(height/(h*gap))+2)
        spots = [(width/2+(c-(columns-1)/2+(r % 2)*.5-.25)*w*gap, height/2+(r-(rows-1)/2)*h*gap) for r in range(rows) for c in range(columns)]
    else:
        spots = [(width/2, height/2)]
    for x, y in spots:
        box = pdf.Rect(x-w/2, y-h/2, x+w/2, y+h/2)
        if box.intersects(page.rect):
            page.show_pdf_page(box, mark, 0, rotate=lean)
    return result


def remove(doc):
    """Take out the watermark. Returns False when some of it could not be found any more."""
    clean = True
    for number in range(len(doc)):
        page = doc[number]
        contents = page.get_contents()
        kept = [x for x in contents if doc.xref_get_key(x, MARK)[0] == "null"]
        if len(kept) < len(contents):
            doc.xref_set_key(page.xref, "Contents", "["+" ".join(f"{x} 0 R" for x in kept)+"]")
            continue
        for x in contents:
            data = doc.xref_stream(x) or b""
            if b"MHWater" in data:
                less = BLOCK.sub(b"", data)
                clean &= b"MHWater" not in less
                doc.update_stream(x, less)
    for key in (KEY, PICTURE):
        doc.xref_set_key(doc.pdf_catalog(), key, "null")
    doc._reset_page_refs()
    return clean


def add(doc, settings, picture=None):
    pages = page_range(settings["pages"], len(doc)) if settings["pages"].strip() else range(len(doc))
    made = {}
    with motif(settings, picture) as mark:
        try:
            for number in pages:
                doc[number].wrap_contents()
                page = doc[number]
                size = round(page.rect.width, 1), round(page.rect.height, 1)
                if size not in made:
                    made[size] = sheet(mark, *size, settings)
                before = page.get_contents()
                page.show_pdf_page(page.rect*page.derotation_matrix, made[size], 0, rotate=page.rotation, keep_proportion=False)
                page = doc[number]
                new = [x for x in page.get_contents() if x not in before]
                data = b"\n".join(doc.xref_stream(x) for x in new)
                part = doc.get_new_xref()
                doc.update_object(part, f"<</{MARK} true>>")
                doc.update_stream(part, b"/Artifact <</Type/Background/MHWater true>> BDC\nq\n"+data+b"\nQ\nEMC\n", new=True)
                order = [part]+before if settings["behind"] else before+[part]
                doc.xref_set_key(page.xref, "Contents", "["+" ".join(f"{x} 0 R" for x in order)+"]")
        finally:
            for item in made.values():
                item.close()
    doc._reset_page_refs()


def apply(doc, settings, picture=None):
    if saved(doc):
        remove(doc)
    add(doc, settings, picture)
    root = doc.pdf_catalog()
    doc.xref_set_key(root, KEY, pdf.get_pdf_str(json.dumps(settings)))
    if picture and not settings.get("text"):
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, picture, new=True)
        doc.xref_set_key(root, PICTURE, f"{xref} 0 R")


class WatermarkDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win, self.doc = window, window.doc.pdf
        self.old, self.picture = saved(self.doc), saved_picture(self.doc)
        self.wants_removal = False
        start = self.old or DEFAULT
        self.setWindowTitle("Watermark")
        self.resize(880, 600)
        outer = hbox(self, (0, 0, 0, 0), 0)
        self.paper = Paper()
        outer.addWidget(self.paper, 1)
        side = QWidget()
        side.setFixedWidth(410)
        outer.addWidget(side)
        col = vbox(side, (22, 18, 22, 16), 14)
        col.addWidget(label("Watermark", 21, INK, 600))
        form = self.form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(11)
        col.addLayout(form)
        self.kind = self.choice(("Words", "A picture or logo"), 0 if start.get("text") else 1)
        form.addRow("Show", self.kind)
        self.text = QComboBox()
        self.text.setEditable(True)
        self.text.addItems(PRESETS)
        self.text.setCurrentText(start.get("text") or DEFAULT["text"])
        self.text.lineEdit().setMaxLength(60)
        self.text.setAccessibleName("Words of the watermark")
        self.text.setMinimumHeight(33)
        self.text.currentTextChanged.connect(self.changed)
        self.swatch = Swatch("#"+"".join(f"{round(c*255):02x}" for c in start["color"]))
        self.swatch.picked.connect(self.changed)
        row = hbox(gap=8)
        row.addWidget(self.text, 1)
        row.addWidget(self.swatch)
        self.words_row = QWidget()
        self.words_row.setLayout(row)
        form.addRow("Words", self.words_row)
        self.choose = button("Choose a picture…", "ImagePlus", self.pick, "Choose a picture", "outline")
        form.addRow("Picture", self.choose)
        self.layout_ = self.choice(LAYOUTS, LAYOUTS.index(start["layout"]) if start["layout"] in LAYOUTS else 0)
        form.addRow("Layout", self.layout_)
        self.size = self.slider("Size", 20, 100, start["size"])
        self.opacity = self.slider("Strength", 5, 100, start["opacity"])
        self.place = self.choice(("On top of the page", "Behind the text"), int(start["behind"]))
        form.addRow("Place", self.place)
        self.pages = QLineEdit(start["pages"])
        self.pages.setPlaceholderText("All pages, or for example 2-5, 8")
        self.pages.setMinimumHeight(33)
        self.pages.textChanged.connect(self.changed)
        form.addRow("Pages", self.pages)
        self.note = label("", 13, MUTED)
        self.note.setWordWrap(True)
        col.addWidget(self.note)
        col.addStretch()
        row = hbox(gap=8)
        if self.old:
            row.addWidget(button("Remove", "Trash2", self.drop, "Take out the watermark added earlier"))
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.ok = button("Update" if self.old else "Add", "Check", self.accept, style="primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        col.addLayout(row)
        self.timer = QTimer(self, interval=120, singleShot=True)
        self.timer.timeout.connect(self.refresh)
        # The preview works on a copy of the page, without the earlier watermark.
        self.index = window.doc.index
        with pdf.open() as copy:
            copy.insert_pdf(self.doc, from_page=self.index, to_page=self.index, links=False)
            remove(copy)
            self.plain = copy.tobytes()
        self.kind.currentIndexChanged.connect(self.arrange)
        self.arrange()

    def choice(self, values, index):
        box = QComboBox()
        box.addItems(values)
        box.setCurrentIndex(index)
        box.setMinimumHeight(33)
        box.currentIndexChanged.connect(self.changed)
        return box

    def slider(self, name, low, high, value):
        bar, shown = QSlider(Qt.Orientation.Horizontal), label("", 13, MUTED)
        bar.setRange(low, high)
        bar.setAccessibleName(name)
        shown.setFixedWidth(42)
        bar.valueChanged.connect(lambda v: shown.setText(f"{v} %"))
        bar.setValue(round(value))
        shown.setText(f"{round(value)} %")
        bar.valueChanged.connect(self.changed)
        row = hbox(gap=10)
        row.addWidget(bar, 1)
        row.addWidget(shown)
        self.form.addRow(name, row)
        return bar

    def arrange(self, *_):
        self.form.setRowVisible(self.words_row, self.kind.currentIndex() == 0)
        self.form.setRowVisible(self.choose, self.kind.currentIndex() == 1)
        self.choose.setText("  "+("Choose another picture…" if self.picture else "Choose a picture…"))
        self.changed()

    def pick(self, path=None):
        path = path or QFileDialog.getOpenFileName(self, "Choose a picture", "", "Pictures (*.png *.jpg *.jpeg *.bmp *.webp *.heic *.heif)")[0]
        if not path:
            return
        import photos
        try:
            image = photos.read(path)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Watermark", str(exc))
            return
        if max(image.width(), image.height()) > 900:
            image = image.scaled(900, 900, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.picture = png_bytes(image)
        self.arrange()

    def settings(self):
        return {"text": self.text.currentText().strip() if self.kind.currentIndex() == 0 else "", "color": list(rgb(self.swatch.color)),
                "opacity": self.opacity.value(), "size": self.size.value(), "layout": self.layout_.currentText(),
                "behind": self.place.currentIndex() == 1, "pages": self.pages.text().strip()}

    def changed(self, *_):
        if hasattr(self, "timer"):
            self.timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.changed()

    def refresh(self):
        settings, note, good = self.settings(), "", True
        with pdf.open("pdf", self.plain) as copy:
            try:
                count = len(self.doc)
                chosen = page_range(settings["pages"], count) if settings["pages"] else range(count)
                if not settings["text"] and self.kind.currentIndex() == 0:
                    raise ValueError("Type the words of the watermark first.")
                if not settings["text"] and not self.picture:
                    raise ValueError("Choose a picture first.")
                if self.index in chosen:
                    add(copy, {**settings, "pages": ""}, self.picture)
                    if settings["behind"]:
                        note = "On scans and pages with a colored background, a watermark behind the text can be hidden."
                else:
                    note = f"Page {self.index+1} is not one of the chosen pages."
            except ValueError as exc:
                note, good = str(exc), False
            page, ratio = copy[0], self.devicePixelRatioF()
            zoom = min((self.paper.width()-36)/page.rect.width, (self.paper.height()-36)/page.rect.height)*ratio
            pix = page.get_pixmap(matrix=pdf.Matrix(zoom, zoom), alpha=False)
            image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            image.setDevicePixelRatio(ratio)
            self.paper.image = image
        self.ok.setEnabled(good)
        self.note.setText(note)
        self.paper.update()

    def drop(self):
        self.wants_removal = True
        super().accept()

    def accept(self):
        self.refresh()
        if self.ok.isEnabled():
            super().accept()


def run(window):
    dialog = WatermarkDialog(window)
    doc = window.doc
    while dialog.exec():
        if dialog.wants_removal:
            clean = []
            if window.change(lambda: clean.append(remove(doc.pdf)), True):
                if clean[0]:
                    window.notice("Watermark removed. Press Ctrl+Z to undo.")
                else:
                    QMessageBox.information(window, "Watermark", "Some of it was changed by a later edit and is still on the page.")
            break
        settings = dialog.settings()
        if window.change(lambda: apply(doc.pdf, settings, dialog.picture), True):
            window.notice("Watermark updated." if dialog.old else "Watermark added. Choose the same tool to change or remove it.")
            break
    dialog.deleteLater()
