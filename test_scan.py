"""Photos of paper turned into straight, clean pages, and PDFs made to fit a size limit."""
from math import cos, radians, sin
from unittest.mock import patch
import random
import unittest

import pymupdf as pdf
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

import operations
import scan
from document import Document
from scan_dialog import ScanDialog
from test_easy import EasyTests
from widgets import LEFT

W, H = 1500, 2000
RGB = QImage.Format.Format_RGB32


def sheet(w=1240, h=1754, color=(250, 248, 244), text="Invoice number"):
    image = QImage(w, h, RGB)
    image.fill(QColor(*color))
    p = QPainter(image)
    font = QFont("Arial")
    font.setPixelSize(44)
    p.setFont(font)
    p.setPen(QColor(25, 25, 35))
    for n in range(h//75-4):
        p.drawText(110, 230+n*75, f"{text} {n+1} is ready to be paid")
    p.fillRect(110, 70, 400, 80, QColor(180, 30, 40))
    p.end()
    return image


def camera(w, h, tilt=0, turn=0, roll=0, far=420):
    """The corners of a sheet (in mm) as a phone camera sees them."""
    lens, out = .72*H, []
    tilt, turn, roll = map(radians, (tilt, turn, roll))
    for x, y in ((-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2)):
        x, y, z = x*cos(roll)-y*sin(roll), x*sin(roll)+y*cos(roll), 0
        y, z = y*cos(tilt), y*sin(tilt)
        x, z = x*cos(turn)+z*sin(turn), -x*sin(turn)+z*cos(turn)+far
        out.append(((lens*x/z+W/2)/W, (lens*y/z+H/2)/H))
    return out


def photo(desk, corners, page, shadow=110):
    image = QImage(W, H, RGB)
    image.fill(QColor(*desk))
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    chance = random.Random(3)
    for _ in range(50):
        p.setPen(QPen(QColor(*(max(0, min(255, c+chance.randint(-12, 12))) for c in desk)), chance.randint(4, 16)))
        y = chance.randint(0, H)
        p.drawLine(0, y, W, y+chance.randint(-40, 40))
    size = QPolygonF([QPointF(0, 0), QPointF(page.width(), 0), QPointF(page.width(), page.height()), QPointF(0, page.height())])
    p.setTransform(QTransform.quadToQuad(size, QPolygonF([QPointF(x*W, y*H) for x, y in corners])))
    p.drawImage(0, 0, page)
    p.resetTransform()
    dim = QLinearGradient(0, 0, W, H)
    dim.setColorAt(0, QColor(0, 0, 0, 0))
    dim.setColorAt(1, QColor(0, 0, 0, shadow))
    p.fillRect(image.rect(), dim)
    p.end()
    return image


DESKS = {"dark": (60, 45, 35), "blue": (40, 60, 95), "wood": (150, 110, 70), "pale": (200, 194, 182)}
VIEWS = {"above": {}, "tilted": dict(tilt=32), "from the side": dict(turn=22, tilt=10), "turned": dict(roll=17, tilt=12)}


class ScanTests(EasyTests):
    def save(self, image, name="photo.jpg"):
        path = self.root/name
        self.assertTrue(image.save(str(path), quality=90))
        return path

    def test_sheet_is_found_on_any_desk(self):
        for name, desk in DESKS.items():
            for view, angles in VIEWS.items():
                with self.subTest(name, view=view):
                    real = camera(210, 297, **angles, far=480)
                    found = scan.corners(photo(desk, real, sheet()))
                    self.assertIsNotNone(found)
                    for (x, y), (u, v) in zip(found, real):
                        self.assertLess(max(abs(x-u), abs(y-v)), .008)
                    wide, high = scan.shape_of(found, W, H)
                    self.assertAlmostEqual(high/wide, 1.414, delta=.05)

    def test_no_sheet_is_made_up(self):
        full = photo((250, 248, 244), [(-.02, -.02), (1.02, -.02), (1.02, 1.02), (-.02, 1.02)], sheet())
        self.assertIsNone(scan.corners(full))
        empty = photo(DESKS["wood"], [(0, 0), (.001, 0), (.001, .001), (0, .001)], sheet())
        self.assertIsNone(scan.corners(empty))

    def test_page_is_white_without_shadow_and_text_is_dark(self):
        real = camera(210, 297, tilt=20, far=480)
        path = self.save(photo(DESKS["wood"], real, sheet(), shadow=150))
        points = scan.corners(scan.load(path, 1100))
        for look in scan.LOOKS[:3]:
            with self.subTest(look), scan.build([(path, points)], look, "Automatic") as doc:
                self.assertEqual([round(v) for v in doc[0].rect[2:]], [595, 842])
                shade = doc[0].get_pixmap(dpi=100, colorspace=pdf.csGRAY)
                blank = [shade.pixel(x, y)[0] for x in (20, 400, 800) for y in (30, 1150)]
                self.assertGreater(min(blank), 235, "the paper should be white")
                self.assertLess(min(shade.samples), 60, "the letters should be dark")
        with scan.build([(path, points)], scan.LOOKS[2], "Automatic") as doc:
            self.assertEqual(doc[0].get_images()[0][4], 1)

    def test_words_can_be_read_afterwards(self):
        path = self.save(photo(DESKS["dark"], camera(210, 297, tilt=25, roll=5, far=400), sheet()))
        with scan.build([(path, scan.corners(scan.load(path, 1100)))], scan.LOOKS[0], "A4") as doc:
            operations.recognize(doc[0], "eng")
            self.assertGreater(doc[0].get_text().count("Invoice number"), 15)

    def test_card_has_its_real_size(self):
        card = sheet(1012, 638, (205, 225, 245), "Card")
        paths = [self.save(photo(DESKS[d], camera(85.6, 54, tilt=15, far=130), card), d+".jpg") for d in ("dark", "wood", "pale")]
        sheets = [(p, scan.corners(scan.load(p, 1100))) for p in paths]
        self.assertTrue(all(points for _, points in sheets))
        with scan.build(sheets, scan.LOOKS[3], scan.LAYOUTS[3]) as doc:
            self.assertEqual(len(doc), 2)
            boxes = [pdf.Rect(i["bbox"]) for page in doc for i in page.get_image_info()]
            self.assertEqual(len(boxes), 3)
            for box in boxes:
                self.assertAlmostEqual(box.width/72*25.4, 85.6, delta=.2)
                self.assertAlmostEqual(box.height/72*25.4, 54, delta=.2)
            self.assertFalse(boxes[0].intersects(boxes[1]))

    def test_corners_that_cross_are_refused(self):
        crossed = [(0, 0), (1, 1), (1, 0), (0, 1)]
        self.assertFalse(scan.usable(crossed))
        with self.assertRaises(ValueError):
            scan.pull(sheet(), crossed, 100, 100)
        points = [(.1, .1), (.9, .1), (.9, .9), (.1, .9)]
        self.assertEqual(scan.turned(scan.turned(points, 1), 3), points)

    def test_window(self):
        first = self.save(photo(DESKS["dark"], camera(210, 297, far=480), sheet()), "one.jpg")
        second = self.save(photo((250, 248, 244), [(-.02, -.02), (1.02, -.02), (1.02, 1.02), (-.02, 1.02)], sheet()), "two.jpg")
        (self.root/"bad.jpg").write_bytes(b"not a photo")
        with patch("scan_dialog.QMessageBox.warning") as told:
            dialog = ScanDialog(self.w, [first, second, self.root/"bad.jpg"], "open.pdf")
        self.assertIn("bad.jpg", told.call_args[0][2])
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        self.assertEqual(dialog.list.count(), 2)
        editor, one = dialog.editor, dialog.photos[0]
        self.assertTrue(one.sure and not dialog.photos[1].sure)
        spot, before = editor.spots()[0].toPoint(), one.points
        QTest.mousePress(editor, LEFT, pos=spot)
        QTest.mouseMove(editor, spot+QPointF(12, 9).toPoint())
        QTest.mouseRelease(editor, LEFT, pos=spot)
        self.assertGreater(one.points[0][0], before[0][0])
        self.assertEqual(one.points[1:], before[1:])
        QTest.keyClick(editor, Qt.Key.Key_Left)
        dialog.again()
        self.assertEqual(one.points, before)
        dialog.turn()
        self.assertEqual(one.points, scan.turned(before, 1))
        dialog.layout_.setCurrentIndex(3)
        self.assertEqual(dialog.look.currentIndex(), 3)
        dialog.draw()
        self.assertEqual(len(dialog.preview.parts), 2)
        dialog.layout_.setCurrentIndex(0)
        dialog.make(True)
        self.assertTrue(dialog.add and len(dialog.result_doc) == 2)
        dialog.result_doc.close()

    def test_pages_go_into_the_open_pdf_or_a_new_one(self):
        path = self.save(photo(DESKS["dark"], camera(210, 297, far=480), sheet()))
        self.open("letter.pdf", pages=2)
        for add, tabs, pages in ((True, 1, 3), (False, 2, 1)):
            def chosen(dialog, add=add):
                dialog.make(add)
                return True
            with patch.object(ScanDialog, "exec", chosen):
                self.w.scan_photos([path])
            self.assertEqual((len(self.w.sessions), len(self.w.doc.pdf)), (tabs, pages))
            if add:
                self.w.undo.click()
                self.assertEqual(len(self.w.doc.pdf), 2)

    # Fitting a size limit

    def heavy(self, pages=2):
        chance = random.Random(5)
        rows = [bytes(min(255, max(0, 190+45*((x//30+y//30) % 2)+chance.randint(-14, 14))) for x in range(1240)) for y in range(60)]
        picture = pdf.Pixmap(pdf.csRGB, pdf.Pixmap(pdf.csGRAY, 1240, 1754, b"".join(rows[y % 60] for y in range(1754)), False)).tobytes("jpeg", jpg_quality=88)
        doc = pdf.open()
        for _ in range(pages):
            page = doc.new_page()
            page.insert_image(page.rect, stream=picture+bytes([_]))
            page.insert_text((60, 60), "Keep these words")
        return doc

    def test_copy_fits_the_limit_with_the_best_quality(self):
        model = Document(self.heavy(), False)
        # Ordinary serialization generates a new trailer ID whose encoded size varies.
        def snapshot():
            return model.pdf.tobytes(garbage=3, deflate=True, no_new_id=True)
        original = snapshot()
        full = len(original)
        steps = []
        for limit in (full*2, full//2, full//8):
            result, size, step = operations.compress_to(model, limit)
            with result:
                self.assertLessEqual(size, limit)
                self.assertIn("Keep these words", result[1].get_text())
                steps.append(step)
        self.assertEqual(steps[0], 0)
        self.assertLess(steps[1], steps[2])
        after = snapshot()
        self.assertEqual(len(after), full, "the open PDF must not change")
        self.assertTrue(after == original, "compression changed source bytes")

    def test_fixed_quality_copy_preserves_source(self):
        with self.heavy(1) as doc:
            model = Document(doc, False)
            before = doc.tobytes(no_new_id=True)
            output = self.root / "fixed-quality.pdf"
            operations.compress(model, output, 96, 65)
            with pdf.open(output) as saved:
                self.assertIn("Keep these words", saved[0].get_text())
                self.assertTrue(saved[0].get_images())
            self.assertTrue(doc.tobytes(no_new_id=True) == before, "Fixed quality changed input")

    def test_limit_from_the_window(self):
        self.heavy().save(self.root/"big.pdf")
        self.w.open_path(self.root/"big.pdf")
        target = self.root/"small.pdf"
        with patch.object(self.w, "destination", return_value=str(target)):
            self.w.compress_to_limit("100 kb")
            self.assertLessEqual(target.stat().st_size, 100000)
            target.unlink()
            with patch("studio.QMessageBox.question", return_value=QMessageBox.StandardButton.No) as asked:
                self.w.compress_to_limit("5 KB")
            self.assertTrue(asked.called)
            self.assertFalse(target.exists())
            errors = []
            self.w.error = errors.append
            for wrong in ("small", "", "1 KB", "-5 MB"):
                self.w.compress_to_limit(wrong)
            self.assertEqual(len(errors), 4)
        with patch.object(self.w, "destination", return_value=str(self.root/"big.pdf")):
            self.w.compress_to_limit("100 KB")
        self.assertEqual(len(errors), 5)

    def test_interrupted_compression_releases_trials_and_allows_retry(self):
        original_open = pdf.open
        trials = []

        def track(*args, **kwargs):
            candidate = original_open(*args, **kwargs)
            trials.append(candidate)
            return candidate

        def cancel():
            if len(trials) == 2:
                raise InterruptedError

        with pdf.open() as source:
            source.new_page().insert_text((50, 70), "Retry sample")
            model = Document(source, False)
            before = source.tobytes(no_new_id=True)
            with patch.object(operations.pdf, "open", track):
                with self.subTest("cancel after two candidates"):
                    with self.assertRaises(InterruptedError):
                        operations.compress_to(model, 1, cancel)
                    self.assertEqual([doc.is_closed for doc in trials], [True, True])
                trials.clear()
                with self.subTest("failure before candidate is measured"):
                    with patch.object(pdf.Document, "rewrite_images", side_effect=RuntimeError("rewrite failed")):
                        with self.assertRaisesRegex(RuntimeError, "rewrite failed"):
                            operations.compress_to(model, 1)
                    self.assertEqual([doc.is_closed for doc in trials], [True, True])
            self.assertEqual(source.tobytes(no_new_id=True), before)
            result, size, step = operations.compress_to(model, 100000)
            with result:
                self.assertIn("Retry sample", result[0].get_text())
                self.assertLessEqual(size, 100000)
                self.assertEqual(step, 0)

    def test_locked_pdf_stays_locked(self):
        model = Document(self.heavy(1), False, "secret12")
        result, size, _ = operations.compress_to(model, 120000)
        with result:
            from document import write_copy
            write_copy(result, self.root/"locked.pdf", model.password, use_objstms=1)
        self.assertLessEqual((self.root/"locked.pdf").stat().st_size, 121000)
        with pdf.open(self.root/"locked.pdf") as check:
            self.assertTrue(check.needs_pass and check.authenticate("secret12"))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ScanTests):
        setattr(ScanTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
