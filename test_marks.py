"""Photos from iPhones, ticks on printed forms, and links."""
from pathlib import Path
from unittest.mock import patch
import unittest

import pymupdf as pdf
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

import convert
import links
import objects
import photos
import scan
from test_easy import EasyTests
from widgets import LEFT, load_image

ASSETS = Path(__file__).resolve().parent/"assets"
SAMPLE, TURNED = ASSETS/"selftest-photo.heic", ASSETS/"selftest-turned.heic"


def red_bar(image):
    """Where the red bar of the sample picture is, as fractions."""
    spots = [(x, y) for x in range(0, image.width(), 8) for y in range(0, image.height(), 8)
             if image.pixelColor(x, y).red() > 130 and image.pixelColor(x, y).green() < 90]
    return sum(x for x, _ in spots)/len(spots)/image.width(), sum(y for _, y in spots)/len(spots)/image.height()


class MarkTests(EasyTests):
    def at(self, x, y, index=0):
        return self.w.canvas.area_of(index, pdf.Rect(x, y, x, y)).topLeft().toPoint()

    def click(self, x, y):
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(x, y))

    def drag(self, x0, y0, x1, y1):
        canvas = self.w.canvas
        QTest.mousePress(canvas, LEFT, pos=self.at(x0, y0))
        QTest.mouseMove(canvas, self.at((x0+x1)/2, (y0+y1)/2))
        QTest.mouseMove(canvas, self.at(x1, y1))
        QTest.mouseRelease(canvas, LEFT, pos=self.at(x1, y1))

    def ticks(self, index=0):
        doc = self.w.doc.pdf
        return [i for i in objects.listing(doc, doc[index]) if i[3] == "Tick"]

    # Photos

    def test_iphone_photo_opens_the_right_way_up(self):
        for path, size, spot in ((SAMPLE, (600, 800), (.38, .24)), (TURNED, (800, 600), (.24, .62))):
            image = photos.read(path)
            self.assertEqual((image.width(), image.height()), size)
            for a, b in zip(red_bar(image), spot):
                self.assertAlmostEqual(a, b, delta=.02)

    def test_iphone_photo_works_everywhere(self):
        renamed = self.root/"IMG_0001.jpg"          # Phones and chat apps often give the wrong ending.
        renamed.write_bytes(SAMPLE.read_bytes())
        for path in (SAMPLE, renamed):
            with convert.to_pdf(path, self.root) as doc:
                self.assertEqual(doc.extract_image(doc[0].get_images()[0][0])["ext"], "jpeg")
            self.assertIsNotNone(scan.corners(scan.load(path, 1100)))
            self.assertFalse(QImage.fromData(load_image(path)).isNull())
        self.w.open_path(SAMPLE)
        self.assertEqual(len(self.w.doc.pdf), 1)

    def test_broken_or_unsupported_photo_is_explained(self):
        bad = self.root/"bad.heic"
        bad.write_bytes(SAMPLE.read_bytes()[:900])
        with self.assertRaisesRegex(ValueError, "HEIC|read"):
            photos.read(bad)

    def test_photo_keeps_its_quality_but_not_its_hidden_details(self):
        image = QImage(900, 700, QImage.Format.Format_RGB32)
        for x in range(900):
            for y in range(0, 700):
                if (x//9+y//7) % 5 == 0:
                    image.setPixelColor(x, y, QColor(x % 256, y % 256, 90))
        plain = self.root/"plain.jpg"
        image.save(str(plain), quality=90)
        data = plain.read_bytes()
        def segment(kind, body):
            return b"\xff"+bytes([kind])+(len(body)+2).to_bytes(2, "big")+body
        def exif(turn):
            return segment(0xe1, b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0"+bytes([turn])+b"\0\0\0\0\0\0SECRET PLACE")
        photo = self.root/"photo.jpg"
        photo.write_bytes(data[:2]+exif(1)+segment(0xfe, b"SECRET NOTE")+data[2:]+b"SECRET MOTION VIDEO")
        kept = photos.packed(photo)
        self.assertNotIn(b"SECRET", kept)
        self.assertEqual(QImage.fromData(kept).convertToFormat(image.format()), QImage(str(plain)).convertToFormat(image.format()))
        with convert.to_pdf(photo, self.root) as doc:
            self.assertLess(len(doc.tobytes()), len(data)*1.1+3000)
        photo.write_bytes(data[:2]+exif(6)+data[2:])
        turned = photos.packed(photo)
        self.assertEqual(QImage.fromData(turned).width(), 700)
        self.assertNotIn(b"SECRET", turned)
        broken = self.root/"cut.jpg"
        broken.write_bytes(data[:len(data)//2])
        try:
            photos.packed(broken)
        except ValueError:
            pass

    # Ticks

    def form(self, rotation=0):
        with pdf.open() as doc:
            page = doc.new_page()
            page.draw_rect((100, 100, 112, 112), color=(0, 0, 0))
            page.draw_rect((100, 140, 112, 152), color=(0, 0, 0))
            page.insert_text((120, 110), "Yes, I agree")
            page.set_rotation(rotation)
            doc.save(self.root/f"form{rotation}.pdf")
        self.w.open_path(self.root/f"form{rotation}.pdf")

    def test_tick_lands_in_the_printed_box(self):
        for rotation in (0, 90):
            with self.subTest(rotation):
                self.form(rotation)
                self.w.select("Tick")
                target = (pdf.Rect(100, 100, 112, 112)*self.w.doc.page.rotation_matrix).normalize()
                self.click(target.x0+2, target.y1-2)
                (_, box, meta, _), = self.ticks()
                self.assertEqual(meta["mark"], "Tick")
                self.assertTrue(target.contains(box))
                self.assertEqual(self.w.canvas.tool, "Tick", "the tool stays on for the next box")
                self.click(300, 300)
                self.assertEqual(len(self.ticks()), 2)
                self.click(target.x0+6, target.y0+6)
                self.assertEqual(len(self.ticks()), 1, "a second click removes the tick")
                self.w.undo.click()
                self.assertEqual(len(self.ticks()), 2)

    def test_tick_can_be_changed_and_fixed(self):
        self.form()
        self.w.select("Tick")
        self.w.options.mark.setCurrentText("Cross")
        self.w.options.size.setValue(24)
        self.click(300, 300)
        item, = self.ticks()
        self.assertAlmostEqual(item[1].width, 24, delta=.1)
        self.w.select("Hand")
        self.w.canvas.choose(0, item[0])
        self.w.options.refresh()
        for mark in objects.TICKS:
            self.w.options.mark.setCurrentText(mark)
            self.assertEqual(self.ticks()[0][2]["mark"], mark)
            shade = self.w.doc.page.get_pixmap(clip=pdf.Rect(285, 285, 315, 315), dpi=144, colorspace=pdf.csGRAY)
            dark = sum(v < 120 for v in shade.samples)/len(shade.samples)
            self.assertGreater(dark, .03)
            self.assertLess(dark, .5)
        objects.flatten(self.w.doc.pdf)
        self.assertFalse(self.ticks())
        self.assertLess(min(self.w.doc.pdf[0].get_pixmap(clip=pdf.Rect(290, 290, 310, 310), colorspace=pdf.csGRAY).samples), 120)

    # Links

    def answer(self, kind=0, text="", page=1, drop=False, line=False):
        def chosen(dialog):
            dialog.kind.setCurrentIndex(kind)
            dialog.text.setText(text)
            dialog.page.setValue(page)
            dialog.line.setChecked(line)
            dialog.drop() if drop else dialog.accept()
            return dialog.result()
        return patch.object(links.LinkDialog, "exec", chosen)

    def test_addresses(self):
        good = {"example.com": "https://example.com", " www.a.co.in/x?y=1#z ": "https://www.a.co.in/x?y=1#z", "HTTP://a.org": "HTTP://a.org",
                "example.com:8080/a": "https://example.com:8080/a", "https://हिन्दी.भारत/पेज": "https://हिन्दी.भारत/पेज"}
        for typed, full in good.items():
            self.assertEqual(links.address(typed), full)
        self.assertEqual(links.address("mailto:me@example.com", 1), "mailto:me@example.com")
        for typed, kind in (("", 0), ("hello", 0), ("two words.com", 0), ("javascript:alert(1)", 0), ("file:///c:/a.exe", 0), ("me@", 1), ("example.com", 1)):
            with self.subTest(typed), self.assertRaises(ValueError):
                links.address(typed, kind)
        self.assertEqual(links.guess("(www.example.com)."), (0, "www.example.com"))
        self.assertEqual(links.guess("me@example.com"), (1, "me@example.com"))
        self.assertIsNone(links.guess("Read more"))

    def test_link_is_added_changed_and_removed(self):
        for rotation in (0, 90):
            with self.subTest(rotation):
                self.open("many.pdf", pages=3)
                self.w.doc.pdf[0].set_rotation(rotation)
                self.w.canvas.invalidate()
                self.w.sync(True)
                self.w.select("Link")
                with self.answer(0, "example.com"):
                    self.drag(80, 200, 220, 240)
                found = lambda: self.w.canvas.details(0)["links"]
                (box, link), = found()
                self.assertEqual(link["uri"], "https://example.com")
                for a, b in zip(box, (80, 200, 220, 240)):
                    self.assertAlmostEqual(a, b, delta=2)
                with self.answer(2, page=3):
                    self.click(150, 220)
                (again, link), = found()
                self.assertEqual((link["kind"], link["page"]), (pdf.LINK_GOTO, 2))
                self.assertAlmostEqual(again.x0, box.x0, delta=.1)
                self.w.select("Hand")
                self.click(150, 220)
                self.assertEqual(self.w.doc.index, 2)
                self.w.go(0)
                self.w.select("Link")
                with self.answer(drop=True):
                    self.click(150, 220)
                self.assertFalse(found())
                self.w.undo.click()
                self.assertEqual(len(found()), 1)
                self.w.remove_link(0, found()[0][1])
                self.assertFalse(found())
                self.w.doc.saved = self.w.doc.rev

    def test_links_sit_where_they_are_seen(self):
        """On turned and cropped pages too, for new links and for links that were already in the file."""
        for rotation in (0, 90, 180, 270):
            for crop in (None, (50, 60, 500, 700)):
                with self.subTest(rotation, crop=crop), pdf.open() as doc:
                    doc.new_page()
                    page = doc.new_page()
                    if crop:
                        page.set_cropbox(crop)
                    page.draw_rect((100, 100, 140, 120), color=(0, 0, 0), fill=(0, 0, 0))
                    page.set_rotation(rotation)
                    square = (pdf.Rect(100, 100, 140, 120)*page.rotation_matrix).normalize()
                    links.add(doc, 1, [square], "https://example.com/पेज")
                    links.add(doc, 1, [square+(0, 40, 0, 40)], 0)
                    web, jump = doc[1].get_links()
                    for a, b in zip(web["from"], square):
                        self.assertAlmostEqual(a, b, delta=.1)
                    self.assertTrue(web["uri"].isascii())
                    self.assertEqual(jump["page"], 0)

    def test_selected_words_become_a_link(self):
        with pdf.open() as doc:
            doc.new_page().insert_text((72, 100), "Visit www.example.com today")
            doc.save(self.root/"words.pdf")
        self.w.open_path(self.root/"words.pdf")
        self.w.canvas.words = (0, 1, 1)
        self.w.show_options()
        self.assertTrue(self.w.options.link.isVisibleTo(self.w.options))
        dialog = links.LinkDialog(self.w, words=self.w.canvas.picked_text())
        self.assertEqual((dialog.kind.currentIndex(), dialog.text.text()), (0, "www.example.com"))
        dialog.deleteLater()
        with self.answer(0, "www.example.com", line=True):
            self.w.options.link.click()
        page = self.w.doc.pdf[0]
        self.assertEqual(page.get_links()[0]["uri"], "https://www.example.com")
        self.assertTrue(page.get_links()[0]["from"].intersects(page.search_for("www.example.com")[0]))
        self.assertEqual([a.type[1] for a in page.annots()], ["Underline"])
        self.w.doc.pdf.save(self.root/"saved.pdf")
        with pdf.open(self.root/"saved.pdf") as saved:
            self.assertEqual(len(saved[0].get_links()), 1)

    def test_wrong_address_keeps_the_window_open(self):
        self.open()
        dialog = links.LinkDialog(self.w)
        dialog.text.setText("not an address")
        with patch("links.QMessageBox.warning") as told:
            dialog.accept()
        self.assertTrue(told.called)
        self.assertEqual(dialog.result(), 0)
        dialog.deleteLater()


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(MarkTests):
        setattr(MarkTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
