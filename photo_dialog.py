"""Shows what was found in a photo of a signature or stamp, and lets the user correct it."""
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QWidget

import cutout
import theme
from widgets import INK, MUTED, button, hbox, label, load_image, png_bytes, vbox


class Picture(QWidget):
    """The photo, with a box around the mark. Drag to draw another box."""
    def __init__(self, image, picked):
        super().__init__()
        self.image, self.picked = image, picked
        self.shown = QPixmap.fromImage(image.scaled(900, 900, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.box = self.start = self.end = None
        self.setMinimumSize(380, 320)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Photo. Drag a box around the part you want")

    def frame(self):
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2, (self.height()-size.height())/2, size.width(), size.height())

    def to_image(self, point):
        area = self.frame()
        zoom = self.image.width()/area.width()
        return QPointF(min(max(0, (point.x()-area.x())*zoom), self.image.width()), min(max(0, (point.y()-area.y())*zoom), self.image.height()))

    def mousePressEvent(self, e):
        self.start = self.end = self.to_image(e.position())

    def mouseMoveEvent(self, e):
        if self.start:
            self.end = self.to_image(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if not self.start:
            return
        area = QRectF(self.start, self.to_image(e.position())).normalized().toRect()
        self.start = None
        self.update()
        if area.width() > 12 and area.height() > 12:
            self.picked(area)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = self.frame()
        p.drawPixmap(area, self.shown, QRectF(self.shown.rect()))
        zoom = area.width()/self.image.width()
        box = QRectF(self.start, self.end).normalized() if self.start else QRectF(self.box) if self.box else None
        if box:
            shown = QRectF(area.x()+box.x()*zoom, area.y()+box.y()*zoom, box.width()*zoom, box.height()*zoom).adjusted(-3, -3, 3, 3)
            p.setPen(QPen(QColor("white"), 4))
            p.drawRoundedRect(shown, 4, 4)
            p.setPen(QPen(QColor("#c62828"), 2))
            p.drawRoundedRect(shown, 4, 4)
        p.end()


class Result(QWidget):
    """The mark on white paper."""
    def __init__(self):
        super().__init__()
        self.mark, self.text = None, ""
        self.setMinimumSize(250, 320)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(QColor(theme.color("#cdcdcd")))
        p.setBrush(QColor("white"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        room = self.rect().adjusted(18, 18, -18, -18)
        if self.mark is None:
            p.setPen(QColor("#5f6368"))
            p.drawText(room, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.text)
        else:
            size = self.mark.size().scaled(room.size(), Qt.AspectRatioMode.KeepAspectRatio)
            place = QRect(0, 0, size.width(), size.height())
            place.moveCenter(room.center())
            p.drawImage(place, self.mark)
        p.end()


class PhotoDialog(QDialog):
    def __init__(self, parent, path, kind):
        super().__init__(parent)
        self.kind, self.area, self.result_data = kind, None, None
        self.image = QImage.fromData(load_image(path))
        self.setWindowTitle(f"Use a photo of a {kind}")
        self.resize(780, 520)
        col = vbox(self, (22, 18, 22, 18), 12)
        col.addWidget(label(f"Only the {kind} is used", 21, INK, 600))
        tip = label(f"The green box shows what was found. If it isn’t right, drag a box around the {kind}.", 13, MUTED)
        tip.setWordWrap(True)
        col.addWidget(tip)
        row = hbox(gap=14)
        self.picture = Picture(self.image, self.choose)
        self.preview = Result()
        row.addWidget(self.picture, 3)
        row.addWidget(self.preview, 2)
        col.addLayout(row, 1)
        row = hbox(gap=8)
        self.whole = QCheckBox("Use the whole picture")
        self.whole.setToolTip("Only the paper is removed. Useful when something is missing")
        self.whole.toggled.connect(self.find)
        row.addWidget(self.whole)
        self.auto = button("Find again", "Scan", lambda: self.choose(None), f"Look for the {kind} in the whole photo")
        row.addWidget(self.auto)
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.use = button(f"Use this {kind}", "Check", self.accept, style="primary")
        self.use.setDefault(True)
        row.addWidget(self.use)
        col.addLayout(row)
        self.find()

    def choose(self, area):
        self.area = area
        self.find()

    def find(self, *_):
        self.auto.setVisible(self.area is not None)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            mark, box = cutout.cut(self.image, "whole" if self.whole.isChecked() else self.kind, self.area)
            self.preview.mark, self.picture.box = mark, box
            self.result_data = png_bytes(mark)
        except ValueError as exc:
            self.preview.mark, self.preview.text, self.picture.box, self.result_data = None, str(exc), self.area, None
        finally:
            QApplication.restoreOverrideCursor()
        self.use.setEnabled(self.result_data is not None)
        self.picture.update()
        self.preview.update()


def from_photo(parent, path, kind):
    """The transparent mark as PNG data, or None when cancelled."""
    dialog = PhotoDialog(parent, path, kind)
    try:
        return dialog.result_data if dialog.exec() else None
    finally:
        dialog.deleteLater()
