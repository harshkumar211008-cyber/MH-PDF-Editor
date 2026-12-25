"""Rubber stamps drawn as transparent pictures, with curved text and uneven ink."""
from datetime import date, datetime
from pathlib import Path
import base64
import bisect
import json
import math
import random

from PySide6.QtCore import Qt, QRectF, QPointF, QSizeF
from PySide6.QtGui import QImage, QPainter, QPen, QColor, QFont, QFontMetricsF, QPixmap, QRadialGradient, qGray
from PySide6.QtWidgets import QDialog, QComboBox, QLineEdit, QCheckBox, QFormLayout, QLabel, QGridLayout, QPushButton, QMessageBox, QTabWidget, QWidget

import theme
from widgets import CENTER, HAND, INK, MUTED, Swatch, button, hbox, label, png_bytes, vbox

TILE = "QPushButton{background:white;border:1px solid #c9d4ea;border-radius:9px} QPushButton:hover,QPushButton:focus{border:2px solid #587bf2}"
INKS = {"Blue": "#1f3fa8", "Violet": "#5b2a9d", "Red": "#c4202b", "Green": "#13703c", "Black": "#222428"}
READY = [("PAID", "Red"), ("RECEIVED", "Blue"), ("APPROVED", "Green"), ("CANCELLED", "Red"),
         ("ORIGINAL", "Blue"), ("COPY", "Violet"), ("CONFIDENTIAL", "Red"), ("DRAFT", "Black")]


def face(size, bold=True):
    font = QFont("Arial")
    font.setPixelSize(max(1, round(size)))
    font.setBold(bold)
    return font


def fitted(text, width, size):
    """The largest font up to size that keeps text within width."""
    room = QFontMetricsF(face(size)).horizontalAdvance(text) or 1
    return face(min(size, size*width/room))


def curved(p, text, center, across, down, size, share, below=False):
    """Write text along the top or bottom of an oval, reading left to right.

    share is the largest part of the whole outline that the text may cover.
    """
    if not text:
        return
    side = 1 if below else -1
    steps = 720
    angles = [-math.pi+2*math.pi*i/steps for i in range(steps+1)]
    points = [(across*math.sin(a), side*down*math.cos(a)) for a in angles]
    lengths = [0]
    for a, b in zip(points, points[1:]):
        lengths.append(lengths[-1]+math.dist(a, b))
    metrics = QFontMetricsF(face(size))
    spacing = size*.12
    total = sum(metrics.horizontalAdvance(c) for c in text)+spacing*(len(text)-1)
    if total > lengths[-1]*share:
        smaller = lengths[-1]*share/total
        size, spacing = size*smaller, spacing*smaller
        metrics = QFontMetricsF(face(size))
        total = sum(metrics.horizontalAdvance(c) for c in text)+spacing*(len(text)-1)
    p.setFont(face(size))
    place = lengths[-1]/2-total/2
    for char in text:
        width = metrics.horizontalAdvance(char)
        angle = angles[min(steps, bisect.bisect_left(lengths, place+width/2))]
        p.save()
        p.translate(center+QPointF(across*math.sin(angle), side*down*math.cos(angle)))
        p.rotate(math.degrees(math.atan2(-side*down*math.sin(angle), across*math.cos(angle))))
        p.drawText(QPointF(-width/2, size*.36), char)
        p.restore()
        place += width+spacing


def inked(logo, color):
    """A one-color version of a logo, the way a rubber stamp would print it."""
    image = QImage.fromData(logo).convertToFormat(QImage.Format.Format_ARGB32)
    if image.isNull():
        raise ValueError("The logo could not be read.")
    if max(image.width(), image.height()) > 320:
        image = image.scaled(320, 320, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    dark = [[image.pixelColor(x, y) for x in range(image.width())] for y in range(image.height())]
    levels = [(255-qGray(c.rgb()))*c.alphaF() for row in dark for c in row]
    # Pale logos still need to print clearly.
    strongest = max(max(levels, default=0), 1)
    ink = QColor(color)
    for i, level in enumerate(levels):
        ink.setAlpha(min(255, round(level*255/strongest)))
        image.setPixelColor(i % image.width(), i//image.width(), ink)
    return image


def star(p, center, size):
    points = [QPointF(center.x()+r*math.sin(i*math.pi/5), center.y()-r*math.cos(i*math.pi/5))
              for i in range(10) for r in [size if i % 2 == 0 else size*.42]]
    p.save()
    p.setBrush(p.pen().color())
    p.drawPolygon(points)
    p.restore()


def worn(image, seed):
    """Thin the ink unevenly, like a hand-pressed rubber stamp."""
    chance = random.Random(seed)
    W, H = image.width(), image.height()
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(16):
        spot, radius = QPointF(chance.random()*W, chance.random()*H), W*chance.uniform(.08, .24)
        fade = QRadialGradient(spot, radius)
        fade.setColorAt(0, QColor(0, 0, 0, chance.randint(25, 95)))
        fade.setColorAt(1, QColor(0, 0, 0, 0))
        p.setBrush(fade)
        p.drawEllipse(spot, radius, radius)
    for _ in range(W*H//420):
        p.setBrush(QColor(0, 0, 0, chance.randint(60, 230)))
        r = chance.uniform(.5, 1.9)
        p.drawEllipse(QPointF(chance.random()*W, chance.random()*H), r, r)
    p.end()


def draw_stamp(shape, top="", middle="", bottom="", color="#1f3fa8", ink=True, tilt=0, seed=7, logo=None):
    """Return PNG bytes for a round, oval, rectangular or borderless signatory stamp."""
    top, middle, bottom = (t.strip() for t in (top, middle, bottom))
    if not (top or middle or bottom or logo):
        raise ValueError("Enter some text for the stamp.")
    picture = inked(logo, color) if logo and shape != "Signatory" else None
    ring = shape in ("Round", "Oval")
    logo_room = 0
    if shape == "Round":
        W = H = 720
    elif shape == "Oval":
        W, H = 960, 640
    elif shape == "Signatory":
        top = top if top.casefold().startswith("for ") or not top else "For "+top
        bottom = bottom or "Authorised Signatory"
        H = 400
        W = round(min(1300, max(620, *(QFontMetricsF(face(58)).horizontalAdvance(t)+60 for t in (top, bottom)))))
    else:
        lines = [t for t in (top, middle, bottom) if t]
        H = 230 if len(lines) < 2 else 330 if len(lines) == 2 else 420
        widest = max((QFontMetricsF(face(130 if t == middle else 62)).horizontalAdvance(t) for t in lines), default=0)
        logo_room = H-80 if picture else 0
        W = round(min(1300, max(H*1.5, widest+130+logo_room)))
    image = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    pen = QColor(color)
    center = QPointF(W/2, H/2)

    def show(area):
        size = QSizeF(picture.size()).scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
        p.drawImage(QRectF(area.center()-QPointF(size.width()/2, size.height()/2), size), picture)

    if ring:
        half, tall = W/2-15, H/2-15
        for inset, width in ((0, 13), (23, 4), (127, 5)):
            p.setPen(QPen(pen, width))
            p.drawEllipse(center, half-inset, tall-inset)
        p.setPen(pen)
        curved(p, top.upper(), center, half-75, tall-75, 66, .46 if bottom else .65)
        curved(p, bottom.upper(), center, half-75, tall-75, 58, .37, True)
        if bottom:
            for side in (-1, 1):
                star(p, center+QPointF(side*(half-75)*.985, (tall-75)*.17), 19)
        parts = middle.split("\n")[:3] if middle else []
        room = tall-127
        if picture:
            share = room*(1.35 if not parts else .85)
            show(QRectF(W/2-half*.5, H/2-(share/2 if not parts else room*.72), half, share))
        if parts:
            size = min({1: 104, 2: 82, 3: 62}[len(parts)], room*(.5/len(parts) if picture else 1))
            y = H/2+room*.18 if picture else H/2-len(parts)/2*size*1.2
            for i, part in enumerate(parts):
                p.setFont(fitted(part, half*(.85 if picture else 1.07), size))
                p.drawText(QRectF(0, y+i*size*1.2, W, size*1.2), CENTER, part)
        elif not picture:
            star(p, center, 78)
    elif shape == "Signatory":
        p.setPen(pen)
        for text, y in ((top, 0), (bottom, H-80)):
            p.setFont(fitted(text or " ", W-40, 58))
            p.drawText(QRectF(10, y, W-20, 80), CENTER, text)
        if middle:
            p.setFont(fitted(middle, W-40, 46))
            p.drawText(QRectF(10, H-140, W-20, 60), CENTER, middle)
    else:
        p.setPen(QPen(pen, 13))
        p.drawRoundedRect(QRectF(9, 9, W-18, H-18), 22, 22)
        p.setPen(QPen(pen, 4))
        p.drawRoundedRect(QRectF(27, 27, W-54, H-54), 12, 12)
        if picture:
            show(QRectF(48, 48, H-96, H-96) if lines else QRectF(48, 48, W-96, H-96))
        rows = [(t, 130 if t == middle else 62) for t in (top, middle, bottom) if t]
        total = sum(size*1.15 for _, size in rows)
        y = (H-total)/2
        p.setPen(pen)
        for text, size in rows:
            p.setFont(fitted(text, W-110-logo_room, size))
            p.drawText(QRectF(45+logo_room, y, W-90-logo_room, size*1.15), CENTER, text)
            y += size*1.15
    p.end()
    if ink:
        worn(image, seed)
    if tilt:
        from PySide6.QtGui import QTransform
        image = image.transformed(QTransform().rotate(tilt), Qt.TransformationMode.SmoothTransformation)
    return png_bytes(image)


def from_recipe(recipe):
    """Draw a stamp from its saved settings, with today's date when it asks for one."""
    shape, middle = recipe.get("shape", "Round"), str(recipe.get("middle", "")).strip()
    if recipe.get("date"):
        middle = ("\n" if shape in ("Round", "Oval") else " ").join(t for t in (middle, today()) if t)
    logo = base64.b64decode(recipe["logo"]) if recipe.get("logo") else None
    return draw_stamp(shape, str(recipe.get("top", "")), middle, str(recipe.get("bottom", "")),
                      INKS.get(recipe.get("ink"), INKS["Blue"]), bool(recipe.get("real", True)),
                      -7 if recipe.get("tilted") else 0, logo=logo)


def today():
    return date.today().strftime("%d %b %Y").upper()


class StampDialog(QDialog):
    """Choose a ready-made stamp, make a company stamp, or load a photo of a real one."""
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.folder = Path(parent.data.root)/"Stamps"
        self.folder.mkdir(exist_ok=True)
        self.logo = None
        self.settings = settings
        self.result_data = None
        self.setWindowTitle("Stamp")
        col = vbox(self, (22, 20, 22, 18), 12)
        col.addWidget(label("Choose a stamp", 21, INK, 600))
        self.saved_title = label("Your saved stamps", 13, MUTED, 600)
        col.addWidget(self.saved_title)
        self.saved = hbox(gap=8)
        col.addLayout(self.saved)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        col.addWidget(self.tabs)
        quick, own = QWidget(), QWidget()
        self.tabs.addTab(quick, "Ready-made")
        self.tabs.addTab(own, "Make your own")
        outer, col = col, vbox(quick, (0, 14, 0, 0), 12)
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, (text, ink) in enumerate(READY):
            tile = QPushButton()
            tile.setFixedSize(142, 58)
            pix = QPixmap()
            pix.loadFromData(draw_stamp("Rectangle", middle=text, color=INKS[ink]))
            tile.setIcon(pix)
            tile.setIconSize(pix.size().scaled(122, 42, Qt.AspectRatioMode.KeepAspectRatio))
            tile.setCursor(HAND)
            tile.setAccessibleName(text.title()+" stamp")
            tile.setStyleSheet(TILE)
            tile.clicked.connect(lambda _=False, t=text, c=ink: self.ready(t, c))
            grid.addWidget(tile, i//4, i % 4)
        col.addLayout(grid)
        self.dated = QCheckBox("Add today’s date to these")
        col.addWidget(self.dated)
        col.addStretch()
        col = vbox(own, (0, 14, 0, 0), 10)
        body = hbox(gap=22)
        col.addLayout(body)
        form = QFormLayout()
        form.setVerticalSpacing(9)
        body.addLayout(form, 1)
        self.shape = QComboBox()
        self.shape.addItems(["Round", "Oval", "Rectangle"])
        self.shape.addItem("Company signatory, no border", "Signatory")
        self.top, self.middle, self.bottom = QLineEdit(), QLineEdit(), QLineEdit()
        self.top.setPlaceholderText("Company name")
        self.middle.setPlaceholderText("Leave empty for a star")
        self.bottom.setPlaceholderText("City")
        self.date = QCheckBox("Show today’s date in the center")
        self.ink = QComboBox()
        self.ink.addItems(list(INKS))
        self.real = QCheckBox("Uneven ink, like a real stamp")
        self.real.setChecked(True)
        self.tilted = QCheckBox("Tilt slightly")
        try:
            saved = json.loads(settings.value("stamp", "{}"))
            self.shape.setCurrentIndex(max(0, self.shape.findData("Signatory") if saved.get("shape") == "Signatory" else self.shape.findText(saved.get("shape", "Round"))))
            self.ink.setCurrentText(saved.get("ink", "Blue"))
            for name in ("top", "middle", "bottom"):
                getattr(self, name).setText(saved.get(name, ""))
                getattr(self, name).setMaxLength(48)
            self.date.setChecked(bool(saved.get("date")))
            self.real.setChecked(bool(saved.get("real", True)))
            self.tilted.setChecked(bool(saved.get("tilted")))
            if saved.get("logo"):
                self.logo = (self.folder/"last-logo.png").read_bytes()
        except (ValueError, TypeError, AttributeError, OSError):
            pass
        self.logo_button = button("Add logo…", "ImagePlus", self.pick_logo, "Print your logo in the stamp’s ink color", "outline")
        for name, item in (("Shape", self.shape), ("Top", self.top), ("Center", self.middle), ("", self.date),
                           ("Bottom", self.bottom), ("Logo", self.logo_button), ("Ink", self.ink), ("", self.real), ("", self.tilted)):
            form.addRow(name, item)
        self.preview = QLabel()
        self.preview.setFixedSize(236, 236)
        self.preview.setAlignment(CENTER)
        self.preview.setStyleSheet("background:white;border:1px solid #dae0ec;border-radius:10px")
        self.preview.setAccessibleName("Stamp preview")
        body.addWidget(self.preview)
        self.keep = QCheckBox("Save this stamp for next time")
        col.addWidget(self.keep)
        col = outer
        note = label("Use only stamps you are authorised to use.", 12, MUTED)
        col.addWidget(note)
        bar = hbox(gap=8)
        bar.addWidget(button("Use a photo of a stamp…", "ImagePlus", self.photo, style="outline"))
        bar.addStretch()
        bar.addWidget(button("Cancel", None, self.reject))
        self.use = button("Use this stamp", "Check", self.apply, style="primary")
        self.use.setDefault(True)
        bar.addWidget(self.use)
        col.addLayout(bar)
        for item in (self.top, self.middle, self.bottom):
            item.textChanged.connect(self.show_preview)
        for item in (self.shape, self.ink):
            item.currentIndexChanged.connect(self.show_preview)
        for item in (self.date, self.real, self.tilted):
            item.toggled.connect(self.show_preview)
        self.tabs.currentChanged.connect(lambda i: self.use.setVisible(i == 1))
        self.tabs.setCurrentIndex(1 if self.top.text() else 0)
        self.use.setVisible(self.tabs.currentIndex() == 1)
        self.show_saved()
        self.show_preview()

    def kind(self):
        return self.shape.currentData() or self.shape.currentText()

    def recipe(self):
        return {"shape": self.kind(), "ink": self.ink.currentText(), "top": self.top.text(),
                "middle": self.middle.text(), "bottom": self.bottom.text(), "date": self.date.isChecked(),
                "real": self.real.isChecked(), "tilted": self.tilted.isChecked(),
                "logo": base64.b64encode(self.logo).decode() if self.logo else None}

    def show_saved(self):
        while self.saved.count():
            item = self.saved.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        shown = 0
        for path in sorted(self.folder.glob("stamp-*"), reverse=True):
            try:
                data = path.read_bytes() if path.suffix == ".png" else from_recipe(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError, AttributeError):
                continue
            tile = QPushButton()
            tile.setFixedSize(88, 76)
            pix = QPixmap()
            pix.loadFromData(data)
            tile.setIcon(pix)
            tile.setIconSize(pix.size().scaled(76, 62, Qt.AspectRatioMode.KeepAspectRatio))
            tile.setCursor(HAND)
            tile.setAccessibleName("Saved stamp")
            tile.setToolTip("Click to use. Right-click to delete.")
            tile.setStyleSheet(TILE)
            tile.clicked.connect(lambda _=False, d=data: self.finish(d))
            tile.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tile.customContextMenuRequested.connect(lambda _, p=path: self.delete_saved(p))
            self.saved.addWidget(tile)
            shown += 1
            if shown == 6:
                break
        self.saved_title.setVisible(bool(shown))
        if shown:
            self.saved.addStretch()

    def delete_saved(self, path):
        buttons = QMessageBox.StandardButton
        if QMessageBox.question(self, "Delete stamp", "Delete this saved stamp?",
                                buttons.Yes | buttons.No, buttons.No) == buttons.Yes:
            path.unlink(missing_ok=True)
            self.show_saved()

    def finish(self, data):
        self.result_data = data
        self.accept()

    def store(self, content, suffix):
        name = "stamp-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+suffix
        (self.folder/name).write_bytes(content)

    def pick_logo(self):
        if self.logo:
            self.logo = None
        else:
            from PySide6.QtWidgets import QFileDialog
            from widgets import photo_signature
            path = QFileDialog.getOpenFileName(self, "Choose your logo", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp *.heic *.heif)")[0]
            if not path:
                return
            try:
                image = QImage.fromData(photo_signature(path))
                self.logo = png_bytes(image.scaled(320, 320, Qt.AspectRatioMode.KeepAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation))
            except Exception as exc:
                QMessageBox.warning(self, "Logo", str(exc))
        self.show_preview()

    def build(self):
        return from_recipe(self.recipe())

    def show_preview(self, *_):
        signatory = self.kind() == "Signatory"
        self.logo_button.setText("  Remove logo" if self.logo else "  Add logo…")
        self.logo_button.setEnabled(not signatory)
        self.middle.setPlaceholderText("Optional" if signatory or self.logo else "Leave empty for a star" if self.kind() in ("Round", "Oval") else "For example PAID")
        self.bottom.setPlaceholderText("Authorised Signatory" if signatory else "City")
        try:
            pix = QPixmap()
            pix.loadFromData(self.build())
            pix = pix.scaled(436, 436, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(2)
            self.preview.setPixmap(pix)
            self.use.setEnabled(True)
        except ValueError:
            self.preview.setText("Enter some text")
            self.use.setEnabled(False)

    def ready(self, text, ink):
        self.result_data = draw_stamp("Rectangle", middle=text, bottom=today() if self.dated.isChecked() else "", color=INKS[ink])
        self.accept()

    def photo(self):
        from PySide6.QtWidgets import QFileDialog
        from photo_dialog import from_photo
        path = QFileDialog.getOpenFileName(self, "Choose a picture of the stamp", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp *.heic *.heif)")[0]
        if path:
            try:
                data = from_photo(self, path, "stamp")
                if not data:
                    return
                if self.keep.isChecked():
                    self.store(data, ".png")
                self.finish(data)
            except Exception as exc:
                QMessageBox.warning(self, "Stamp", str(exc))

    def apply(self):
        recipe = self.recipe()
        self.result_data = from_recipe(recipe)
        if self.keep.isChecked():
            self.store(json.dumps(recipe).encode("utf-8"), ".json")
        if self.logo:
            (self.folder/"last-logo.png").write_bytes(self.logo)
        self.settings.setValue("stamp", json.dumps({**recipe, "logo": bool(self.logo)}))
        self.settings.sync()
        self.accept()
