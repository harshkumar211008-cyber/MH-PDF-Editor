"""Make QR codes and barcodes, and read the ones on a page."""
from urllib.parse import quote
import re

import pymupdf as pdf
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QWidget

import links
from widgets import INK, MUTED, button, hbox, label, vbox

KINDS = ("Website", "UPI payment", "Phone number", "E-mail", "Wi-Fi", "Text", "Barcode")
FIELDS = {"Website": (("Address", "www.example.com"),),
          "UPI payment": (("UPI ID", "name@bank"), ("Name", "Who gets the money"), ("Amount", "Leave empty to let people type it"), ("Note", "For example: Invoice 12")),
          "Phone number": (("Phone", "+91 98765 43210"),),
          "E-mail": (("E-mail", "name@example.com"), ("Subject", "Optional")),
          "Wi-Fi": (("Network", "Name of the Wi-Fi"), ("Password", "Leave empty for an open network")),
          "Text": (("Text", ""),),
          "Barcode": (("Number or text", "INV-2026-001"),)}


def content(kind, values):
    """What the code has to say, so that phones know what to do with it."""
    values = {name: " ".join(text.split()) if name != "Text" else text.strip() for name, text in values.items()}
    first = values[FIELDS[kind][0][0]]
    if not first:
        raise ValueError(f"Fill in {FIELDS[kind][0][0]}.")
    if kind == "Website":
        return links.address(first)
    if kind == "UPI payment":
        if not re.fullmatch(r"[A-Za-z0-9._-]{2,}@[A-Za-z][A-Za-z0-9.-]+", first):
            raise ValueError("Type a full UPI ID, for example name@bank.")
        parts = ["pa="+first]
        if values["Name"]:
            parts.append("pn="+quote(values["Name"]))
        amount = re.sub(r"[₹,\s]|^rs\.?", "", values["Amount"], flags=re.I)
        if amount:
            if not re.fullmatch(r"\d{1,7}(\.\d{1,2})?", amount) or float(amount) <= 0:
                raise ValueError("Type the amount in rupees, for example 250 or 99.50.")
            parts.append(f"am={float(amount):.2f}")
        parts.append("cu=INR")
        if values["Note"]:
            parts.append("tn="+quote(values["Note"]))
        return "upi://pay?"+"&".join(parts)
    if kind == "Phone number":
        number = re.sub(r"[\s().-]", "", first)
        if not re.fullmatch(r"\+?\d{3,15}", number):
            raise ValueError("Type a phone number, for example +91 98765 43210.")
        return "tel:"+number
    if kind == "E-mail":
        return links.address(first, 1)+("?subject="+quote(values["Subject"]) if values["Subject"] else "")
    if kind == "Wi-Fi":
        safe = lambda text: re.sub(r'([\\;,:"])', r"\\\1", text)
        return f"WIFI:T:{'WPA' if values['Password'] else 'nopass'};S:{safe(first)};"+(f"P:{safe(values['Password'])};" if values["Password"] else "")+";"
    if kind == "Barcode" and not re.fullmatch(r"[ -~]{1,60}", first):
        raise ValueError("A barcode can hold up to 60 English letters, numbers and signs.")
    return first


def picture(text, bars=False):
    """The code as a sharp black and white PNG. It is read back before it is used."""
    kind = pdf.mupdf.FZ_BARCODE_CODE128 if bars else pdf.mupdf.FZ_BARCODE_QRCODE
    try:
        small = pdf.Pixmap(pdf.mupdf.fz_new_barcode_pixmap(kind, text, 1, 2, 1, 0))
    except Exception:
        raise ValueError("This is too long for one code. Use a shorter text.") from None
    # Whole dots only, so the edges stay sharp.
    zoom = 6 if bars else max(4, 900//small.width)
    plain = pdf.Pixmap(pdf.csGRAY, small) if small.colorspace is None or small.n != 1 else small
    if plain.alpha:
        plain = pdf.Pixmap(plain, 0)
    image = QImage(plain.samples, plain.width, plain.height, plain.stride, QImage.Format.Format_Grayscale8)
    image = image.scaled(plain.width*zoom, plain.height*zoom, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    from widgets import png_bytes
    if bars:
        # The words below the bars, for people and for scanners that fail.
        with pdf.open() as doc:
            wide, tall = image.width()/6, image.height()/6
            size = min(11, wide*.9/max(1, pdf.get_text_length(text, "helv", 1)))
            page = doc.new_page(width=wide, height=tall+size*1.5)
            page.insert_image((0, 0, wide, tall), stream=png_bytes(image))
            page.insert_text(((wide-pdf.get_text_length(text, "helv", size))/2, tall+size*.95), text, fontsize=size)
            data = page.get_pixmap(matrix=pdf.Matrix(6, 6), colorspace=pdf.csGRAY, alpha=False).tobytes("png")
    else:
        data = png_bytes(image.convertToFormat(QImage.Format.Format_Mono))
    if [found for found, _ in read_picture(pdf.Pixmap(data))] != [text]:
        raise ValueError("This text can’t be put in a code. Try other words.")
    return data


def read_picture(pix):
    """[(text, kind)] for the code in a picture. One at most."""
    if pix.colorspace is None or pix.n-pix.alpha != 1:
        pix = pdf.Pixmap(pdf.csGRAY, pix)
    if pix.alpha:
        pix = pdf.Pixmap(pix, 0)
    try:
        text, kind = pdf.mupdf.fz_decode_barcode_from_pixmap(pix.this, 0)
    except Exception:
        return []
    # Without a code the answer is an explanation with this kind.
    return [(text, pdf.mupdf.fz_string_from_barcode_type(kind))] if text and kind != pdf.mupdf.FZ_BARCODE_NONE else []


def read(page):
    """[(text, kind)] for every code on a page. Pictures and parts of the page are looked at one by one, because a look finds one code."""
    whole = page.rect
    areas = [whole]
    for info in page.get_image_info():
        box = (pdf.Rect(info["bbox"])*page.rotation_matrix).normalize()+(-6, -6, 6, 6)
        areas.append(box & whole)
    # Drawn codes are not pictures, so the page is also cut in overlapping parts.
    for parts in (2, 3, 4):
        w, h = whole.width/parts, whole.height/parts
        areas += [pdf.Rect(x*w-w*.25, y*h-h*.25, x*w+w*1.25, y*h+h*1.25) & whole for y in range(parts) for x in range(parts)]
    found = {}
    for area in areas:
        if area.is_empty or min(area.width, area.height) < 8:
            continue
        zoom = min(4, max(2.2, 700/max(area.width, area.height)))
        pix = page.get_pixmap(matrix=pdf.Matrix(zoom, zoom), clip=area, colorspace=pdf.csGRAY, alpha=False)
        for text, kind in read_picture(pix):
            found.setdefault(text, kind)
    return list(found.items())


class CodeDialog(QDialog):
    """accept() leaves the picture in `data`. With `wants_reading` the codes on the page should be read instead."""
    def __init__(self, window):
        super().__init__(window)
        self.data, self.bars, self.wants_reading = None, False, False
        self.setWindowTitle("QR code")
        self.resize(720, 430)
        outer = vbox(self, (24, 20, 24, 18), 14)
        outer.addWidget(label("QR code or barcode", 21, INK, 600))
        row = hbox(gap=22)
        outer.addLayout(row, 1)
        side = QWidget()
        self.form = QFormLayout(side)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setHorizontalSpacing(16)
        self.form.setVerticalSpacing(10)
        row.addWidget(side, 1)
        self.kind = QComboBox()
        self.kind.addItems(KINDS)
        self.kind.setMinimumHeight(33)
        self.form.addRow("For", self.kind)
        self.inputs = {}
        for kind, fields in FIELDS.items():
            for name, hint in fields:
                if name == "Text":
                    box = QPlainTextEdit()
                    box.setMaximumHeight(120)
                else:
                    box = QLineEdit()
                    box.setMinimumHeight(33)
                    box.setPlaceholderText(hint)
                box.setAccessibleName(name)
                box.textChanged.connect(self.changed)
                self.inputs[kind, name] = box
                self.form.addRow(name, box)
        self.view = QLabel()
        self.view.setFixedSize(230, 230)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setStyleSheet("background:white;border:1px solid #cdcdcd;border-radius:8px")
        self.view.setAccessibleName("Preview of the code")
        row.addWidget(self.view, 0, Qt.AlignmentFlag.AlignTop)
        self.note = label("", 13, MUTED)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(36)
        outer.addWidget(self.note)
        row = hbox(gap=8)
        row.addWidget(button("Read codes on this page", "ScanLine", self.reading, "Show what the codes on the current page say", "outline"))
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.ok = button("Place on page", "Check", self.accept, style="primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        outer.addLayout(row)
        self.timer = QTimer(self, interval=150, singleShot=True)
        self.timer.timeout.connect(self.refresh)
        self.kind.currentIndexChanged.connect(self.arrange)
        self.arrange()

    def arrange(self, *_):
        for (kind, _), box in self.inputs.items():
            self.form.setRowVisible(box, kind == self.kind.currentText())
        self.inputs[self.kind.currentText(), FIELDS[self.kind.currentText()][0][0]].setFocus()
        self.refresh()

    def changed(self, *_):
        self.timer.start()

    def refresh(self):
        kind = self.kind.currentText()
        values = {name: box.toPlainText() if isinstance(box, QPlainTextEdit) else box.text() for (k, name), box in self.inputs.items() if k == kind}
        self.data, self.bars = None, kind == "Barcode"
        self.view.clear()
        try:
            text = content(kind, values)
            self.data = picture(text, self.bars)
            shown = QPixmap()
            shown.loadFromData(self.data)
            self.view.setPixmap(shown.scaled(214, 214, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            note = {"UPI payment": f"Money goes to {values['UPI ID'].strip()}. Check this ID, and scan the code once with your own phone." if kind == "UPI payment" else "",
                    "Wi-Fi": "Anyone who can see this code can join the network."}.get(kind, "Next, click on the page where the code should go.")
        except ValueError as exc:
            note = str(exc)
        self.note.setText(note)
        self.ok.setEnabled(bool(self.data))

    def reading(self):
        self.wants_reading = True
        self.reject()

    def accept(self):
        self.timer.stop()
        self.refresh()
        if self.data:
            super().accept()


class ReadDialog(QDialog):
    def __init__(self, window, found, number):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("Codes on this page")
        self.resize(560, 330)
        col = vbox(self, (24, 20, 24, 18), 13)
        col.addWidget(label(f"Codes on page {number}", 21, INK, 600))
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setAccessibleName("What the codes say")
        self.list.addItems([text for text, _ in found])
        self.list.currentRowChanged.connect(self.arrange)
        col.addWidget(self.list, 1)
        tip = label("Look at an address before you open it. A code can lead anywhere.", 13, MUTED)
        tip.setWordWrap(True)
        col.addWidget(tip)
        row = hbox(gap=8)
        self.open_button = button("Open website", "ExternalLink", self.open, style="outline")
        row.addWidget(self.open_button)
        row.addStretch()
        row.addWidget(button("Close", None, self.reject))
        self.copy_button = button("Copy", "Copy", self.copy, style="primary")
        row.addWidget(self.copy_button)
        col.addLayout(row)
        self.list.setCurrentRow(0)

    def text(self):
        return self.list.currentItem().text() if self.list.currentItem() else ""

    def arrange(self, *_):
        self.open_button.setVisible(bool(re.match(r"https?://", self.text(), re.I)))

    def copy(self):
        QApplication.clipboard().setText(self.text())
        self.win.notice("Copied.")
        super().accept()

    def open(self):
        QDesktopServices.openUrl(QUrl(self.text()))


def run(window):
    dialog = CodeDialog(window)
    done, data, bars, reading = dialog.exec(), dialog.data, dialog.bars, dialog.wants_reading
    dialog.deleteLater()
    if reading:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            found = read(window.doc.page)
        finally:
            QApplication.restoreOverrideCursor()
        if not found:
            window.notice("No QR code or barcode was found on this page.")
            return
        dialog = ReadDialog(window, found, window.doc.index+1)
        dialog.exec()
        dialog.deleteLater()
    elif done and data:
        window.select("Image", data, 170 if bars else 100)
        window.notice("Click where the code should go, or drag to set its size.")
