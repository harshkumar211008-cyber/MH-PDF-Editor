"""Reading the words in scans and pictures: in other processes, on colored backgrounds, and in one picture of a page."""
import os
import unittest
from unittest import mock

import pymupdf as pdf
from PySide6.QtCore import QPointF, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

import lettering
import paragraphs
import reading
from test_easy import EasyTests

TITLE, HINDI = "Reading Room Notice Board", "केंद्रीय पुस्तकालय सूचना"


def notice(band, ink):
    """A page with a colored band holding an English and a Hindi title, and ordinary lines below."""
    page = pdf.open().new_page(width=420, height=300)
    page.draw_rect((0, 40, 420, 120), color=band, fill=band)
    parts = []
    for y, words, name in ((70, TITLE, "arialbold"), (105, HINDI, "nirmalabold")):
        x = 20
        for word in words.split():
            parts.append((x, y, word, name, 16, ink))
            x += lettering.measure(name, word)[0]*16+5
    for n in range(4):
        page.insert_text((20, 160+n*22), "Members must carry this card at all times", fontsize=10)
    lettering.print_words(page, parts)
    return page.get_pixmap(dpi=200).tobytes("jpg", jpg_quality=88)


def scanned(data, width=420, height=300):
    doc = pdf.open()
    page = doc.new_page(width=width, height=height)
    page.insert_image(page.rect, stream=data)
    return doc


def found(text, words):
    text = " ".join(text.split())
    return sum(word in text for word in words.split())


class ReadingTests(EasyTests):
    def test_repeat_scan_jobs_share_only_equal_inputs(self):
        source=scanned(notice((.13,.65,.2),0xffffff))
        data,_,dpi=reading.picture(source[0])
        readers=reading.Readers([(0,data,dpi),(1,data,dpi),(2,data,dpi+1)],"eng")
        try:
            self.assertEqual(len(readers.waiting),2)
            layers={}
            while not readers.done:
                layers.update(readers.poll())
                QApplication.processEvents()
            self.assertEqual(set(layers),{0,1,2})
            self.assertEqual(layers[0],layers[1])
            with pdf.open(stream=layers[0]) as layer:
                self.assertTrue(layer[0].get_text().strip())
        finally:
            readers.stop()

    def test_picture_pixels_unchanged(self):
        source=scanned(notice((.13,.65,.2),0xffffff))
        page=source[0]
        data,area,dpi=reading.picture(page)
        expected=page.get_pixmap(dpi=dpi,clip=area,annots=False,alpha=False,colorspace=pdf.csRGB)
        self.assertEqual(pdf.Pixmap(data).samples,expected.samples)

    def test_words_on_colored_bands(self):
        for band, ink in (((.13, .65, .2), 0xffffff), ((.8, .1, .1), 0xffffff), ((.05, .1, .35), 0xffffff),
                          ((1, .6, .2), 0xffffff), ((1, .9, .3), 0x203070), ((1, 1, 1), 0)):
            page = scanned(notice(band, ink))[0]
            self.assertTrue(reading.recognize(page, "hin+eng"))
            text = page.get_text()
            self.assertEqual(found(text, TITLE), 4, (band, text))
            self.assertEqual(found(text, HINDI), 3, (band, text))
            self.assertEqual(" ".join(text.split()).count("carry this card at all times"), 4)

    def test_frame_fragments_do_not_add_words(self):
        for n in range(10):
            with self.subTest(n=n), pdf.open() as doc:
                page = doc.new_page(width=300, height=52)
                page.draw_rect(page.rect, color=None, fill=(.82,.8,.77))
                page.draw_line((276,0), (276,30+n*2), width=1)
                if n%2:
                    page.draw_line((276,30+n*2), (300,30+n*2), width=1)
                page.insert_text((38,21), "CHECK SAMPLE", fontsize=12)
                page.insert_text((38,38), "Review all printed words", fontsize=12)
                data = page.get_pixmap(dpi=220).tobytes("png")
                with pdf.open("pdf", reading.read(data,"eng",220)) as layer:
                    self.assertEqual(" ".join(layer[0].get_text().split()),
                                     "CHECK SAMPLE Review all printed words")

    def test_interior_bar_survives_border_cleanup(self):
        from PySide6.QtGui import QImage
        with pdf.open() as doc:
            page = doc.new_page(width=340, height=100)
            page.draw_line((12,22),(12,81),width=1)
            page.insert_text((18,45), "I | II", fontsize=14)
            image = QImage.fromData(page.get_pixmap(dpi=200).tobytes("png"))
            before = image.copy()
            reading.clear_border_rules(image,200)
            self.assertEqual(image,before)

    def test_full_width_bands_do_not_create_ocr_text(self):
        from PySide6.QtGui import QImage
        with pdf.open() as doc:
            page = doc.new_page(width=595, height=842)
            for top in (0,830):
                page.draw_rect((0,top,595,top+12), color=None, fill=(.02,.42,.39))
            page.insert_text((46,58), "PRACTICE FILE", fontsize=14)
            page.insert_text((46,792), "Delivery schedule", fontsize=16)
            image = QImage.fromData(page.get_pixmap(dpi=144).tobytes("png")).convertToFormat(QImage.Format.Format_RGB32)
            original = image.copy()
            reading.clear_edge_bands(image,144)
            for y in (0, image.height()-1):
                self.assertEqual(image.pixelColor(0,y).name(), "#ffffff")
            self.assertEqual(image.copy(0,30,1190,1620), original.copy(0,30,1190,1620))
            with pdf.open("pdf", reading.read(page.get_pixmap(dpi=260).tobytes("png"), "eng", 260)) as layer:
                self.assertEqual(" ".join(layer[0].get_text().split()), "PRACTICE FILE Delivery schedule")
            page.insert_text((50,10),"IMPORTANT", fontsize=10, color=(1,1,1))
            image = QImage.fromData(page.get_pixmap(dpi=144).tobytes("png")).convertToFormat(QImage.Format.Format_RGB32)
            before = image.copy()
            reading.clear_edge_bands(image,144)
            self.assertEqual(image.copy(0,0,1190,30), before.copy(0,0,1190,30))

    def test_edge_cleanup_preserves_connected_table_rules(self):
        from PySide6.QtGui import QImage, QPainter, QColor
        for dpi in (144, 260, 300):
            for bottom in (False, True):
                with self.subTest(dpi=dpi, bottom=bottom):
                    width, height = dpi*3, dpi*4
                    band = round(8*dpi/72)
                    image = QImage(width, height, QImage.Format.Format_RGB32)
                    image.fill(QColor("white"))
                    ink = QColor("#153057")
                    painter = QPainter(image)
                    for y in (0, height-band):
                        painter.fillRect(0, y, width, band, ink)
                    # Only one band connects to a table. The opposite one is decorative.
                    y = height-band-dpi if bottom else band
                    for x in (dpi, 2*dpi):
                        painter.fillRect(x, y, 3, dpi, ink)
                    painter.end()
                    expected = image.copy()
                    painter = QPainter(expected)
                    painter.fillRect(0, 0 if bottom else height-band, width, band, QColor("white"))
                    painter.end()
                    reading.clear_edge_bands(image, dpi)
                    self.assertEqual(image, expected)

    def test_stray_signs_are_left_out(self):
        for word in ("-.----", "-ऑ..-ऑ+.--+.-ज+", "न््््््", "...", "--"):
            self.assertTrue(reading.junk(word), word)
        for word in ("/", "(1)", "1.", "Rs.500/-", "e-mail", "नाम:", "।", "&", "C/o", "DOB:", "12/05/1990", "१२"):
            self.assertFalse(reading.junk(word), word)
        doc = pdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_image(pdf.Rect(60, 300, 480, 600), stream=notice((.8, .1, .1), 0xffffff))
        page.insert_text((60, 700), "Page 7   S/o   23/06/2024", fontsize=11)
        page.insert_text((60, 740), "-----", fontsize=11)
        copy = scanned(page.get_pixmap(dpi=200).tobytes("png"), 595, 842)[0]
        self.assertTrue(reading.recognize(copy, "hin+eng"))
        lines = [line for line in copy.get_text().splitlines() if line.strip()]
        for line in lines:
            self.assertTrue(any(c.isalnum() for c in line), lines)
        self.assertIn("23/06/2024", copy.get_text())
        self.assertIn("S/o", copy.get_text())
        self.assertEqual(found(copy.get_text(), HINDI), 3)

    def test_pages_are_read_side_by_side_and_can_be_cancelled(self):
        source = pdf.open()
        for n in range(5):
            page = source.new_page()
            for line in range(20):
                page.insert_text((50, 80+24*line), f"Line {line} of page {'ABCDE'[n]} for reading", fontsize=13)
        doc = pdf.open()
        for page in source:
            doc.new_page().insert_image(pdf.Rect(0, 0, 595, 842), stream=page.get_pixmap(dpi=200).tobytes("png"))
        jobs = []
        for page in doc:
            data, area, dpi = reading.picture(page)
            jobs.append((page.number, data, dpi))
        readers, layers = reading.Readers(jobs, "eng"), {}
        while not readers.done:
            layers.update(readers.poll())
            QApplication.processEvents()
        for n, page in enumerate(doc):
            self.assertTrue(reading.place(page, layers[n], page.rect))
            self.assertIn(f"Line 19 of page {'ABCDE'[n]} for reading", page.get_text())
        readers = reading.Readers(jobs, "eng")
        readers.poll()
        running = [process for process, _ in readers.running.values()]
        self.assertTrue(running)
        readers.stop()
        self.assertTrue(all(process.poll() is not None for process in running))
        self.assertFalse(os.path.exists(readers.folder.name))

    def test_reading_in_the_window_can_be_cancelled(self):
        path = self.root/"scan.pdf"
        scanned(notice((.13, .65, .2), 0xffffff)).save(path)
        self.w.open_path(path)
        def cancel():
            dialog = next(iter(self.w.findChildren(QProgressDialog)), None)
            if dialog:
                dialog.cancel()
            else:
                QTimer.singleShot(20, cancel)
        QTimer.singleShot(20, cancel)
        self.w.read_scan(0)
        self.assertFalse(self.w.doc.pdf[0].get_text().strip())
        self.assertIn("cancelled", self.w.status.text())

    def test_a_scan_with_a_typed_page_number_is_still_read(self):
        doc = scanned(notice((.05, .1, .35), 0xffffff))
        doc[0].insert_text((380, 290), "Page 1", fontsize=8)
        path = self.root/"numbered.pdf"
        doc.save(path)
        self.w.open_path(path)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as asked:
            self.assertTrue(self.w.scan_help(0, QPointF(200, 70)))
        asked.assert_called_once()
        self.assertEqual(found(self.w.doc.pdf[0].get_text(), HINDI), 3)
        # Once read, the page is not offered again.
        self.assertFalse(self.w.scan_help(0, QPointF(200, 70)))

    def test_words_in_one_picture_of_a_page(self):
        for turn in (0, 90):
            doc = pdf.open()
            page = doc.new_page(width=595, height=842)
            # On a turned page the picture is put in turned, so that it reads upright on screen.
            page.set_rotation(turn)
            page.insert_text(pdf.Point(60, 80)*page.derotation_matrix, "An ordinary line of real text above the picture", fontsize=12, rotate=turn)
            page.insert_image(pdf.Rect(60, 300, 480, 600)*page.derotation_matrix, stream=notice((.8, .1, .1), 0xffffff), rotate=turn)
            path = self.root/f"picture{turn}.pdf"
            doc.save(path)
            self.w.open_path(path)
            page = self.w.doc.pdf[0]
            picture = next(p for p in __import__("pictures").listing(page))
            self.assertFalse(reading.has_words(page, picture["box"]))
            self.w.read_picture(0, picture)
            page = self.w.doc.pdf[0]
            self.assertTrue(reading.has_words(page, picture["box"]))
            item = next(i for i in paragraphs.items(page) if "Board" in i["text"])
            self.assertTrue(item["scan"])
            self.assertTrue(picture["box"].contains(item["display"]), (turn, item["display"], picture["box"]))
            self.assertNotIn("Board", next(i for i in paragraphs.items(page) if "ordinary" in i["text"])["text"])
            # A word in the picture can now be changed like any other.
            paragraphs.rewrite(self.w.doc.pdf, page, item, item["text"].replace("Board", "Wall"))
            self.assertIn("Reading Room Notice Wall", [i["text"] for i in paragraphs.items(page)])
            self.w.undo.click()
            self.w.undo.click()


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ReadingTests):
        setattr(ReadingTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
