"""Finding a signature or stamp in a photo, and replacing the open PDF by dropping another."""
from unittest.mock import patch
import random
import unittest

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, Qt, QUrl
from PySide6.QtGui import QColor, QDragMoveEvent, QDropEvent, QFont, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

import cutout
from main import application
from photo_dialog import PhotoDialog
from stamps import draw_stamp
from test_easy import EasyTests
from widgets import LEFT, typed_signature

W, H = 1200, 900


def colored(data, color):
    image = QImage.fromData(data)
    p = QPainter(image)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(image.rect(), QColor(*color))
    p.end()
    return image


def scene(marks, desk=False, text=False, lines=False):
    """A phone photo: warm paper, a shadow, and perhaps a desk, print or ruled lines. Returns (photo, boxes of the marks)."""
    image = QImage(W, H, QImage.Format.Format_RGB32)
    image.fill(QColor(92, 62, 40) if desk else QColor(236, 230, 218))
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    if desk:
        p.save()
        p.translate(120, 70)
        p.rotate(4)
        p.fillRect(0, 0, 930, 690, QColor(236, 230, 218))
        p.restore()
    if lines:
        p.setPen(QPen(QColor(150, 175, 215), 2))
        for y in range(80, H, 56):
            p.drawLine(0, y, W, y)
    if text:
        p.setPen(QColor(35, 35, 38))
        font = QFont("Times New Roman")
        font.setPixelSize(22)
        font.setStyleStrategy(QFont.StyleStrategy.NoSubpixelAntialias)      # Photos have no colored letter edges.
        p.setFont(font)
        for n in range(24):
            if not 13 <= n <= 17:
                p.drawText(70, 55+n*30, "This agreement is made between the supplier and the buyer for goods")
    boxes = []
    for mark, x, y, width in marks:
        mark = mark.copy(cutout.trim(mark)).scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
        p.drawImage(x, y, mark)
        boxes.append(QRect(x, y, mark.width(), mark.height()))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
    light = QLinearGradient(0, 0, W, H)
    light.setColorAt(0, QColor("white"))
    light.setColorAt(1, QColor(130, 130, 140))
    p.fillRect(image.rect(), light)
    p.end()
    return image, boxes


class FinderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        application()
        cls.blue = QImage.fromData(typed_signature("Ravi Kumar"))
        cls.black = colored(typed_signature("Ravi Kumar"), (25, 25, 28))
        cls.stamp = QImage.fromData(draw_stamp("Round", "RAO TRADERS PRIVATE LIMITED", "22 DEC 2026", "DELHI"))
        cls.red = colored(draw_stamp("Round", "RAO TRADERS PRIVATE LIMITED", "22 DEC 2026", "DELHI"), (190, 30, 45))

    def close(self, photo, kind, wanted, slack=14):
        mark, box = cutout.cut(photo, kind)
        for a, b in ((box.left(), wanted.left()), (box.top(), wanted.top()), (box.right(), wanted.right()), (box.bottom(), wanted.bottom())):
            self.assertLess(abs(a-b), slack, (box, wanted))
        self.assertEqual(mark.pixelColor(0, 0).alpha(), 0)
        return mark

    def test_signature(self):
        for name, mark, options in (("plain", self.blue, {}), ("desk", self.blue, dict(desk=True)), ("print", self.blue, dict(text=True)),
                                    ("black on print", self.black, dict(text=True)), ("lines", self.black, {})):
            with self.subTest(name):
                photo, (box,) = scene([(mark, 420, 455, 380)], **options)
                self.close(photo, "signature", box)

    def test_stamp(self):
        for name, mark, options in (("plain", self.stamp, {}), ("desk", self.stamp, dict(desk=True)), ("print", self.red, dict(text=True)), ("lines", self.red, dict(lines=True))):
            with self.subTest(name):
                photo, (box,) = scene([(mark, 420, 300, 300)], **options)
                self.close(photo, "stamp", box)

    def test_signature_and_stamp_on_top_of_each_other(self):
        photo, (stamp, name) = scene([(self.red, 430, 300, 300), (self.blue, 400, 410, 390)], text=True)
        only_stamp = self.close(photo, "stamp", stamp)
        only_name = self.close(photo, "signature", name)
        def share(image, test):
            shown = [image.pixelColor(x, y) for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)]
            shown = [c for c in shown if c.alpha() > 150]
            return sum(test(c) for c in shown)/len(shown)
        self.assertGreater(share(only_stamp, lambda c: c.red() > c.blue()), .95)
        self.assertGreater(share(only_name, lambda c: c.blue() > c.red()), .95)

    def test_result_looks_like_the_photo_on_white(self):
        photo, _ = scene([(self.blue, 420, 455, 380)])
        mark, _ = cutout.cut(photo)
        darkest = min((mark.pixelColor(x, y) for x in range(mark.width()) for y in range(mark.height()) if mark.pixelColor(x, y).alpha() > 250), key=lambda c: c.lightness())
        self.assertLess(darkest.red(), 70)
        self.assertGreater(darkest.blue(), darkest.red()+20)

    def test_nothing_to_find(self):
        random.seed(1)
        empty, _ = scene([])
        for kind in ("signature", "stamp"):
            with self.assertRaisesRegex(ValueError, "Drag a box"):
                cutout.cut(empty, kind)
        dark = QImage(300, 200, QImage.Format.Format_RGB32)
        dark.fill(QColor(20, 20, 20))
        with self.assertRaisesRegex(ValueError, "too dark"):
            cutout.cut(dark)

    def test_transparent_picture_is_only_cropped(self):
        image = QImage(400, 300, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.fillRect(100, 80, 120, 60, QColor(10, 20, 30))
        p.end()
        mark, box = cutout.cut(image, "stamp")
        self.assertTrue(QRect(90, 70, 140, 80).contains(box))
        self.assertEqual(mark.pixelColor(mark.width()//2, mark.height()//2), QColor(10, 20, 30))


class WindowTests(EasyTests):
    def test_photo_window_and_drawing_a_box(self):
        photo, (first, second) = scene([(QImage.fromData(typed_signature("Ravi")), 150, 150, 420), (QImage.fromData(typed_signature("Asha")), 800, 650, 200)])
        path = self.root/"photo.png"
        photo.save(str(path))
        dialog = PhotoDialog(self.w, path, "signature")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        self.assertTrue(dialog.picture.box.intersects(first))
        self.assertFalse(dialog.picture.box.intersects(second))
        frame, zoom = dialog.picture.frame(), dialog.picture.frame().width()/W
        spot = lambda x, y: QPoint(round(frame.x()+x*zoom), round(frame.y()+y*zoom))
        QTest.mousePress(dialog.picture, LEFT, pos=spot(740, 600))
        QTest.mouseMove(dialog.picture, spot(900, 700))
        QTest.mouseRelease(dialog.picture, LEFT, pos=spot(1060, 800))
        self.assertTrue(second.adjusted(-15, -15, 15, 15).contains(dialog.picture.box))
        self.assertTrue(QImage.fromData(dialog.result_data).width() < 260)
        dialog.whole.setChecked(True)
        self.assertTrue(dialog.use.isEnabled())
        dialog.close()
        dialog.deleteLater()

    def drop(self, path, over_pages):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(path))])
        area = self.w.side if over_pages else self.w.area
        spot = QPointF(area.mapTo(self.w, area.rect().center()))
        args = Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        self.w.dragMoveEvent(QDragMoveEvent(spot.toPoint(), *args))
        self.assertEqual(self.w.replace_hint.isVisible(), over_pages)
        self.w.dropEvent(QDropEvent(spot, *args))
        self.assertFalse(self.w.replace_hint.isVisible())

    def test_drop_merge_select_pages_and_cancel(self):
        from merge_review import MergeReview
        first = self.open("base.pdf",pages=2,text="Base")
        second = self.make("extra.pdf",pages=2,text="Extra")
        original = [p.read_bytes() for p in (first,second)]
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(second))])
        area = self.w.side
        spot = QPointF(area.mapTo(self.w,QPoint(area.width()//2,area.height()//5)))
        args = Qt.DropAction.CopyAction,data,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier
        def drop():
            self.w.dragMoveEvent(QDragMoveEvent(spot.toPoint(),*args))
            self.assertTrue(self.w.merge_hint.isVisible())
            self.w.dropEvent(QDropEvent(spot,*args))
            self.assertFalse(self.w.merge_hint.isVisible())
        with patch.object(MergeReview,"exec",return_value=0):
            drop()
        self.assertEqual(len(self.w.sessions),1)
        self.assertFalse(self.w.doc.dirty)
        def choose(d):
            self.assertEqual(d.grid.count(),4)
            d.toggle(False)
            self.assertFalse(d.apply_button.isEnabled())
            for n in [1,2]:
                d.grid.item(n).setCheckState(Qt.CheckState.Checked)
            self.assertTrue(d.apply_button.isEnabled())
            d.thumbnail()
            self.assertFalse(d.grid.item(0).icon().isNull())
            return 1
        with patch.object(MergeReview,"exec",choose):
            drop()
        self.assertEqual(len(self.w.sessions),2)
        self.assertEqual(len(self.w.doc.pdf),2)
        target=self.root/"merged-copy.pdf"
        with patch.object(self.w,"destination",return_value=str(target)):
            self.assertTrue(self.w.save_as())
        import pymupdf as pdf
        with pdf.open(target) as saved:
            self.assertIn("Base 2",saved[0].get_text())
            self.assertIn("Extra 1",saved[1].get_text())
        self.assertEqual([p.read_bytes() for p in (first,second)],original)

    def test_drop_on_the_page_list_replaces_the_pdf(self):
        first = self.open("first.pdf")
        self.open("other.pdf")
        self.w.open_path(first)
        before = first.read_bytes()
        new = self.make("new.pdf", pages=5)
        self.drop(new, True)
        self.assertEqual([s.path.name for s in self.w.sessions], ["new.pdf", "other.pdf"])
        self.assertEqual([self.w.files.tabText(i) for i in range(2)], ["new.pdf", "other.pdf"])
        self.assertEqual((self.w.path.name, len(self.w.doc.pdf), self.w.files.currentIndex()), ("new.pdf", 5, 0))
        self.assertEqual(first.read_bytes(), before)
        self.drop(first, False)
        self.assertEqual(len(self.w.sessions), 3)

    def test_replacing_asks_about_unsaved_work_and_survives_bad_files(self):
        self.open("first.pdf")
        self.w.change(lambda: self.w.doc.pdf[0].insert_text((60, 300), "more"))
        new = self.make("new.pdf", pages=5)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            self.drop(new, True)
        self.assertEqual([s.path.name for s in self.w.sessions], ["first.pdf"])
        self.assertTrue(self.w.doc.dirty)
        bad = self.root/"bad.pdf"
        bad.write_bytes(b"not a pdf")
        errors = []
        self.w.error = lambda e: errors.append(str(e))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            self.drop(bad, True)
            self.assertTrue(errors)
            self.assertEqual([s.path.name for s in self.w.sessions], ["first.pdf"])
            self.assertIn("more", self.w.doc.pdf[0].get_text())
            self.drop(new, True)
        self.assertEqual([s.path.name for s in self.w.sessions], ["new.pdf"])


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_"):
        setattr(WindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
