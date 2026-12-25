"""Scanned forms: straightened without losing quality, and made fillable."""
from random import Random
import unittest

import pymupdf as pdf
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage, QPainter

import autoform
import links
import scanlines
from test_autoform import AutoFormTests, TEXTS, TICKS, draw
from test_easy import EasyTests


def scan_of(source, lean=0, dpi=200, specks=1200, shade=0, quality=60, rotation=0):
    """A page as a scanner would save it: one picture, a little crooked and dirty."""
    pix = source[0].get_pixmap(dpi=dpi)
    image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).convertToFormat(QImage.Format.Format_RGB32)
    paper = QImage(image.size(), QImage.Format.Format_RGB32)
    paper.fill(QColor(250, 249, 246))
    p = QPainter(paper)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.translate(image.width()/2, image.height()/2)
    p.rotate(lean)
    p.translate(-image.width()/2, -image.height()/2)
    p.drawImage(0, 0, image)
    p.resetTransform()
    chance = Random(1)
    for _ in range(specks):
        p.fillRect(chance.randrange(image.width()), chance.randrange(image.height()), 2, 2, QColor(150, 150, 150))
    p.fillRect(paper.rect(), QColor(0, 0, 0, shade))
    p.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    paper.save(buffer, "JPEG", quality)
    doc = pdf.open()
    size = (595, 842) if rotation in (0, 180) else (842, 595)
    page = doc.new_page(width=size[0], height=size[1])
    page.insert_image(page.rect, stream=bytes(buffer.data()), rotate=rotation)
    page.set_rotation(rotation)
    return doc


def letter():
    doc = pdf.open()
    page = doc.new_page()
    chance = Random(4)
    for n in range(34):
        page.insert_text((60, 80+n*19), " ".join(chance.choice(("the", "order", "will", "arrive", "on", "Monday", "with", "your", "letter")) for _ in range(chance.randint(5, 13))), fontsize=11)
    return doc


class ScanFormTests(EasyTests):
    printed = AutoFormTests.printed

    def check(self, **how):
        with draw() as plain, scan_of(plain, **how) as doc:
            truth = autoform.find(plain[0])
            page = doc[0]
            scanlines.straighten(page)
            hit, names, extra = set(), 0, []
            for spot in autoform.find(doc[0]):
                match = next((n for n, t in enumerate(truth) if n not in hit and t.kind == spot.kind and
                              (t.box & spot.box).get_area() > .6*max(t.box.get_area(), spot.box.get_area())), None)
                if match is None:
                    extra.append(spot.name)
                else:
                    hit.add(match)
                    names += spot.name in TEXTS | TICKS
            self.assertEqual([t.name for n, t in enumerate(truth) if n not in hit], [])
            self.assertGreaterEqual(names, 13)
            self.assertLessEqual(len(extra), 1, extra)

    def test_straight_scan(self):
        self.check()

    def test_dark_scan(self):
        self.check(shade=60, quality=35)

    def test_crooked_scan(self):
        self.check(lean=2.5)

    def test_turned_and_crooked_scan(self):
        self.check(lean=-1, rotation=90)

    def test_tilt_is_measured_with_and_without_lines(self):
        for source in (draw, letter):
            with source() as plain:
                for lean in (-4, -.7, 0, 1.6):
                    with self.subTest(source.__name__, lean=lean), scan_of(plain, lean, dpi=150) as doc:
                        self.assertAlmostEqual(scanlines.lean(doc[0]), lean, delta=.12)

    def test_pictures_are_not_tilted_by_mistake(self):
        chance = Random(8)
        with pdf.open() as plain:
            page = plain.new_page()
            for _ in range(120):
                x, y = chance.uniform(20, 560), chance.uniform(20, 800)
                page.draw_circle((x, y), chance.uniform(3, 22), color=None, fill=(chance.random()*.6,)*3)
            with scan_of(plain, dpi=100) as doc:
                self.assertFalse(scanlines.straighten(doc[0]))

    def test_straighten_button(self):
        with letter() as plain, scan_of(plain, 3) as doc:
            before = doc.extract_image(doc[0].get_images()[0][0])["image"]
            doc.save(self.root/"letter-scan.pdf")
        self.w.open_path(self.root/"letter-scan.pdf")
        self.w.commands["Straighten"].click()
        doc = self.w.doc.pdf
        self.assertLess(abs(scanlines.lean(doc[0])), .15)
        self.assertEqual(doc.extract_image(doc[0].get_images()[0][0])["image"], before, "the scan itself must not be saved again")
        said = []
        self.w.error = lambda exc: said.append(str(exc))
        self.w.commands["Straighten"].click()
        self.assertIn("No crooked scans", said[-1])
        self.w.undo.click()
        self.assertAlmostEqual(scanlines.lean(self.w.doc.pdf[0]), 3, delta=.15)
        self.w.change(lambda: links.add(self.w.doc.pdf, 0, [(50, 50, 90, 70)], 0))
        self.w.commands["Straighten"].click()
        self.assertIn("added items", said[-1])

    def test_find_fields_button_on_a_scan(self):
        with draw() as plain, scan_of(plain, 1.5) as doc:
            doc.save(self.root/"scan.pdf")
        self.w.open_path(self.root/"scan.pdf")
        self.w.commands["Find fields"].click()
        names = {f.field_name for f in self.w.doc.page.widgets()}
        self.assertGreaterEqual(len(names & (TEXTS | TICKS)), 13)
        self.assertLess(abs(scanlines.lean(self.w.doc.pdf[0])), .15)
        self.assertIn("straightened", self.w.status.text())
        self.w.undo.click()
        self.assertFalse(list(self.w.doc.page.widgets()))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ScanFormTests):
        setattr(ScanFormTests, name, None)
del EasyTests, AutoFormTests

if __name__ == "__main__":
    unittest.main()
