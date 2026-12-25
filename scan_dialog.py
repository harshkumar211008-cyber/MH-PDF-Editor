"""The window for turning phone photos into clean pages: check the corners, choose a look, make the PDF."""
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QListWidget, QListWidgetItem, QMessageBox, QProgressDialog, QWidget

import scan
import theme
from widgets import INK, MUTED, button, hbox, label, vbox

PHOTOS = "Photos (*.jpg *.jpeg *.jfif *.png *.webp *.bmp *.heic *.heif)"
SHOWN = 1100
GREEN = "#c62828"


class Photo:
    """One photo in the list. Only a small copy stays in memory."""
    def __init__(self, path):
        self.path = Path(path)
        self.image = scan.load(path, SHOWN)
        found = scan.corners(self.image)
        self.sure = found is not None
        self.points = found or list(scan.WHOLE)

    def turn(self):
        self.points = scan.turned(self.points, 1)


class Corners(QWidget):
    """The photo with a dot on each corner of the sheet. Drag the dots, or use the arrow keys."""
    def __init__(self, changed):
        super().__init__()
        self.changed, self.photo, self.picture = changed, None, None
        self.held, self.chosen = None, 0
        self.setMinimumSize(360, 380)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Photo with the corners of the paper. Press Space for the next corner and move it with the arrow keys")

    def show_photo(self, photo):
        self.photo, self.held = photo, None
        self.picture = QPixmap.fromImage(photo.image) if photo else None
        self.update()

    def frame(self):
        size = self.photo.image.size().scaled(self.size()-QSize(28, 28), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2, (self.height()-size.height())/2, size.width(), size.height())

    def spots(self):
        area = self.frame()
        return [QPointF(area.x()+x*area.width(), area.y()+y*area.height()) for x, y in self.photo.points]

    def nearest(self, at):
        far = [(p-at).manhattanLength() for p in self.spots()]
        return far.index(min(far)) if min(far) < 44 else None

    def put(self, corner, x, y):
        points = list(self.photo.points)
        points[corner] = min(1, max(0, x)), min(1, max(0, y))
        if scan.usable(points):
            self.photo.points, self.photo.sure = points, True
            self.changed()
        self.update()

    def mousePressEvent(self, e):
        if self.photo and e.button() == Qt.MouseButton.LeftButton:
            self.held = self.nearest(e.position())
            if self.held is not None:
                self.chosen = self.held
                self.offset = self.spots()[self.held]-e.position()
            self.update()

    def mouseMoveEvent(self, e):
        if not self.photo:
            return
        if self.held is None:
            self.setCursor(Qt.CursorShape.SizeAllCursor if self.nearest(e.position()) is not None else Qt.CursorShape.ArrowCursor)
            return
        area, at = self.frame(), e.position()+self.offset
        self.put(self.held, (at.x()-area.x())/area.width(), (at.y()-area.y())/area.height())

    def mouseReleaseEvent(self, e):
        self.held = None
        self.update()

    def keyPressEvent(self, e):
        moves = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if self.photo and e.key() == Qt.Key.Key_Space:
            self.chosen = (self.chosen+1) % 4
            self.update()
        elif self.photo and e.key() in moves:
            step = .01 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else .002
            (dx, dy), (x, y) = moves[e.key()], self.photo.points[self.chosen]
            self.put(self.chosen, x+dx*step, y+dy*step)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        if not self.photo:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area, spots = self.frame(), self.spots()
        p.drawPixmap(area, self.picture, QRectF(self.picture.rect()))
        outside, sheet = QPainterPath(), QPainterPath()
        outside.addRect(area)
        sheet.addPolygon(QPolygonF(spots))
        sheet.closeSubpath()
        p.fillPath(outside.subtracted(sheet), QColor(0, 0, 0, 120))
        for color, wide in (("white", 4), (GREEN, 2)):
            p.setPen(QPen(QColor(color), wide))
            p.drawPolygon(QPolygonF(spots))
        for n, spot in enumerate(spots):
            p.setPen(QPen(QColor("white"), 2.5))
            p.setBrush(QColor("#d97706" if n == self.chosen and (self.hasFocus() or self.held == n) else GREEN))
            p.drawEllipse(spot, 8, 8)
        if self.held is not None:
            self.magnify(p, area, spots[self.held])
        p.end()

    def magnify(self, p, area, spot):
        """An enlarged view of the corner, away from the finger or pointer."""
        size = 132
        box = QRectF(12 if spot.x() > self.width()/2 else self.width()-size-12, 12, size, size)
        round_ = QPainterPath()
        round_.addEllipse(box)
        x, y = self.photo.points[self.held]
        reach = self.photo.image.width()/area.width()*size/6
        p.save()
        p.setClipPath(round_)
        p.fillRect(box, QColor("#1f2328"))
        p.drawPixmap(box, self.picture, QRectF(x*self.picture.width()-reach, y*self.picture.height()-reach, 2*reach, 2*reach))
        p.setPen(QPen(QColor(GREEN), 2))
        middle = box.center()
        for near in ((self.held-1) % 4, (self.held+1) % 4):
            away = self.spots()[near]-spot
            p.drawLine(middle, middle+away*3)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("white"), 3))
        p.drawEllipse(box)


class PagePreview(QWidget):
    """The finished page on its paper."""
    def __init__(self):
        super().__init__()
        self.paper, self.parts = scan.A4, []
        self.setMinimumSize(240, 380)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self.paper
        zoom = min((self.width()-8)/w, (self.height()-8)/h)
        page = QRectF((self.width()-w*zoom)/2, (self.height()-h*zoom)/2, w*zoom, h*zoom)
        p.setPen(QColor(theme.color("#cdcdcd")))
        p.setBrush(QColor("white"))
        p.drawRect(page)
        for place, picture in self.parts:
            p.drawImage(QRectF(page.x()+place.x0*zoom, page.y()+place.y0*zoom, place.width*zoom, place.height*zoom), picture)
        p.end()


class ScanDialog(QDialog):
    """accept() leaves the finished PDF in result_doc and, in add, whether it belongs in the open PDF."""
    def __init__(self, parent, paths, open_name=""):
        super().__init__(parent)
        self.photos, self.result_doc, self.add = [], None, False
        self.setWindowTitle("Scan photos")
        self.setAcceptDrops(True)
        self.resize(1040, 660)
        col = vbox(self, (22, 18, 22, 18), 12)
        col.addWidget(label("Turn photos into clean pages", 21, INK, 600))
        self.tip = label("", 13, MUTED)
        self.tip.setWordWrap(True)
        col.addWidget(self.tip)
        row = hbox(gap=14)
        self.list = QListWidget()
        self.list.setFixedWidth(118)
        self.list.setIconSize(QSize(78, 78))
        self.list.setViewMode(QListWidget.ViewMode.ListMode)
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setStyleSheet(f"QListWidget::item{{padding:5px;border-radius:7px}} QListWidget::item:selected{{background:{theme.color('#fbe3e3')}}}")
        self.list.setAccessibleName("Photos, in page order. Drag to change the order")
        self.list.currentRowChanged.connect(self.pick)
        self.list.model().rowsMoved.connect(lambda *_: self.refresh())
        self.editor, self.preview = Corners(self.refresh), PagePreview()
        row.addWidget(self.list)
        row.addWidget(self.editor, 3)
        row.addWidget(self.preview, 2)
        col.addLayout(row, 1)
        row = hbox(gap=8)
        row.addWidget(button("Add photos", "ImagePlus", self.browse, "Add more photos, in page order"))
        self.remove = button("", "Trash2", self.drop_photo, "Remove this photo from the list")
        row.addWidget(self.remove)
        row.addWidget(button("Turn", "RotateCw", self.turn, "Turn this page to the right"))
        row.addWidget(button("Find edges", "Scan", self.again, "Look for the edges of the paper again"))
        row.addWidget(button("Whole photo", "Maximize", self.whole, "Use the whole photo without cutting anything off"))
        row.addStretch()
        row.addWidget(label("Look", 13, MUTED))
        self.look = QComboBox()
        self.look.addItems(scan.LOOKS)
        self.look.setAccessibleName("Look of the pages")
        row.addWidget(self.look)
        row.addWidget(label("Page", 13, MUTED))
        self.layout_ = QComboBox()
        self.layout_.addItems(scan.LAYOUTS)
        self.layout_.setAccessibleName("Page layout")
        self.layout_.setItemData(3, "Two photos on each A4 page, at the real size of a card (85.6 × 54 mm)", Qt.ItemDataRole.ToolTipRole)
        row.addWidget(self.layout_)
        col.addLayout(row)
        row = hbox(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.into = button("Add to this PDF", "FilePlus2", lambda: self.make(True), f"Add the pages to {open_name}")
        self.into.setVisible(bool(open_name))
        row.addWidget(self.into)
        self.new = button("Make new PDF" if open_name else "Make PDF", "Check", lambda: self.make(False), style="primary")
        self.new.setDefault(True)
        row.addWidget(self.new)
        col.addLayout(row)
        self.wait = QTimer(self, singleShot=True, interval=40)
        self.wait.timeout.connect(self.draw)
        self.look.activated.connect(lambda _: setattr(self, "own_look", True))
        self.own_look = False
        self.look.currentIndexChanged.connect(self.refresh)
        self.layout_.currentIndexChanged.connect(self.layout_changed)
        self.load(paths)

    # The list

    def load(self, paths):
        bad, first = [], self.list.count()
        progress = QProgressDialog("Finding the paper in each photo…", "Stop", 0, len(paths), self.parentWidget())
        progress.setWindowTitle("Scan photos")
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setMinimumDuration(600)
        for n, path in enumerate(paths):
            progress.setValue(n)
            if progress.wasCanceled():
                break
            try:
                photo = Photo(path)
            except (ValueError, OSError):
                bad.append(Path(path).name)
                continue
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, len(self.photos))
            item.setToolTip(photo.path.name)
            self.photos.append(photo)
            self.list.addItem(item)
            self.badge(item)
        progress.close()
        progress.deleteLater()
        if self.list.count() > first:
            self.list.setCurrentRow(first)
        self.refresh()
        if bad:
            QMessageBox.warning(self, "Scan photos", "These files are not photos the app can read:\n\n"+"\n".join(bad[:8])
                                +("\n\nFor iPhone HEIC photos, save or share them as JPG first." if any(b.casefold().endswith((".heic", ".heif")) for b in bad) else ""))

    def badge(self, item):
        photo = self.photos[item.data(Qt.ItemDataRole.UserRole)]
        picture = photo.image.scaled(156, 156, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        item.setIcon(QIcon(QPixmap.fromImage(picture)))

    def ordered(self):
        return [self.photos[self.list.item(n).data(Qt.ItemDataRole.UserRole)] for n in range(self.list.count())]

    def current(self):
        item = self.list.currentItem()
        return self.photos[item.data(Qt.ItemDataRole.UserRole)] if item else None

    def pick(self, _):
        self.editor.show_photo(self.current())
        self.refresh()

    def browse(self):
        self.load(QFileDialog.getOpenFileNames(self, "Choose photos of paper", str(self.photos[-1].path.parent) if self.photos else "", PHOTOS)[0])

    def drop_photo(self):
        self.list.takeItem(self.list.currentRow())
        self.pick(0)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and e.source() is None:
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.load([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()

    # This photo

    def set_points(self, points, sure=True):
        photo = self.current()
        if photo:
            photo.points, photo.sure = points, sure
            self.editor.update()
            self.refresh()

    def turn(self):
        if self.current():
            self.current().turn()
            self.refresh()

    def again(self):
        photo = self.current()
        if photo:
            found = scan.corners(photo.image)
            self.set_points(found or list(scan.WHOLE), found is not None)

    def whole(self):
        self.set_points(list(scan.WHOLE))

    def layout_changed(self, _):
        if not self.own_look:
            # Cards have colored backgrounds, which cleaning would fade.
            self.look.setCurrentIndex(3 if self.layout_.currentIndex() == 3 else 0)
        self.refresh()

    # The result

    def refresh(self, *_):
        photo, count = self.current(), self.list.count()
        for control in (self.remove, self.new, self.into):
            control.setEnabled(count > 0)
        if not photo:
            text = "Add photos of letters, forms, bills or cards. You can also drop them here."
        elif not photo.sure:
            text = "The edges of the paper weren’t clear in this photo. Drag the green dots to its corners, or leave them to use the whole photo."
        else:
            text = "The green line should follow the paper. If it doesn’t, drag the dots to the corners."
        self.tip.setText(text+(f"  Photo {self.list.currentRow()+1} of {count}." if count > 1 and photo else ""))
        self.wait.start()

    def draw(self):
        """Show the page that the chosen photo ends up on."""
        photo, layout, look = self.current(), self.layout_.currentText(), self.look.currentText()
        self.preview.parts = []
        if photo:
            photos, at = [photo], 0
            if layout == scan.LAYOUTS[3]:
                row = self.list.currentRow()//2*2
                photos = self.ordered()[row:row+2]
            for at, each in enumerate(photos):
                paper, ratio = scan.paper_for(each.points, each.image.width(), each.image.height(), layout)
                try:
                    picture = scan.straight(each.image, each.points, look, 900, ratio)
                except ValueError:
                    continue
                place = scan.place_for(at, paper, ratio, picture.width(), picture.height(), layout)
                self.preview.paper = paper
                self.preview.parts.append((place, picture))
        self.preview.update()

    def make(self, add):
        photos = self.ordered()
        progress = QProgressDialog("Making the pages…", "Cancel", 0, len(photos), self)
        progress.setWindowTitle("Scan photos")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(500)

        def tick(done, total):
            progress.setValue(min(done, total-1))
            QApplication.processEvents()
            if progress.wasCanceled():
                raise InterruptedError
        try:
            self.result_doc = scan.build([(p.path, p.points) for p in photos], self.look.currentText(), self.layout_.currentText(), tick)
        except InterruptedError:
            return
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Scan photos", str(exc))
            return
        finally:
            progress.close()
            progress.deleteLater()
        self.add = add
        self.accept()
