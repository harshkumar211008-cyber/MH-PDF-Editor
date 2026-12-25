"""Sideways and upside-down scans are turned upright when their words are read."""
import unittest

import pymupdf as pdf
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QTransform

import lettering
import reading
from test_easy import EasyTests

LINES = ["To the Branch Manager, State Bank, Main Road, Pune.", "I request you to change the address in my account",
         "from my old house to the new one given below.", "Account number 3029 4471 1182, opened in March 2019.",
         "New address: Flat 12, Green Park Society, Baner.", "Please find a copy of my electricity bill attached.",
         "Thanking you, yours faithfully, Rahul Sharma."]
HINDI = ["सभी सदस्यों को सूचित किया जाता है", "पुस्तकालय रविवार को बंद रहेगा", "कृपया अपना कार्ड साथ रखें",
         "यह सूचना सभी के लिए है", "नाम और पता साफ लिखें"]


def letter():
    page = pdf.open().new_page(width=595, height=842)
    page.insert_text((60, 90), "Application for Change of Address", fontsize=18)
    for n, line in enumerate(LINES):
        page.insert_text((60, 130+n*26), line, fontsize=12)
    return page


def hindi():
    page = pdf.open().new_page(width=595, height=842)
    parts = []
    for n, line in enumerate(HINDI):
        x = 60
        for word in line.split():
            parts.append((x, 100+n*34, word, "nirmala", 16, 0))
            x += lettering.measure("nirmala", word)[0]*16+6
    lettering.print_words(page, parts)
    return page


def scan(page, turn=0):
    """A scan of the page, lying turned by some degrees clockwise, as a photo or scanner gives it."""
    image = QImage.fromData(page.get_pixmap(dpi=150).tobytes("png"))
    image = image.transformed(QTransform().rotate(turn))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    doc = pdf.open()
    width, height = (595, 842) if turn % 180 == 0 else (842, 595)
    sheet = doc.new_page(width=width, height=height)
    sheet.insert_image(sheet.rect, stream=bytes(buffer.data()))
    return doc


def first_line(page):
    lines = [" ".join(line.split()) for line in page.get_text(sort=True).splitlines() if line.strip()]
    return lines[0] if lines else ""


class UprightTests(EasyTests):
    def test_common_words(self):
        self.assertGreaterEqual(reading.common(" ".join(LINES)), 12)
        self.assertGreaterEqual(reading.common(" ".join(HINDI)), 6)
        self.assertLessEqual(reading.common("a a a BE IN euueus inyey Alinjuyey sunoA"), 1)

    def test_sideways_and_upside_down_pages_are_turned(self):
        for turn in (90, 270, 180):
            doc = scan(letter(), turn)
            page = doc[0]
            self.assertTrue(reading.recognize(page, "hin+eng"))
            self.assertEqual((page.rotation+turn) % 360, 0, turn)
            self.assertEqual(page.rect.width, 595, turn)
            self.assertIn("Application for Change of Address", first_line(page), turn)
            self.assertIn("faithfully", page.get_text())

    def test_hindi_page_lying_sideways(self):
        page = scan(hindi(), 90)[0]
        self.assertTrue(reading.recognize(page, "hin+eng"))
        self.assertEqual(page.rotation, 270)
        self.assertIn("पुस्तकालय", page.get_text())

    def test_upright_and_sparse_pages_stay(self):
        page = scan(letter())[0]
        self.assertTrue(reading.recognize(page, "hin+eng"))
        self.assertEqual(page.rotation, 0)
        sparse = pdf.open().new_page(width=595, height=842)
        sparse.insert_text((60, 90), "DOB 12/05/1990   ID 4471 2290 1182", fontsize=14)
        page = scan(sparse)[0]
        reading.recognize(page, "hin+eng")
        self.assertEqual(page.rotation, 0)

    def test_a_picture_on_a_page_never_turns_the_page(self):
        page = scan(letter(), 90)[0]
        area = pdf.Rect(0, 0, 842, 595)
        self.assertTrue(reading.recognize(page, "hin+eng", area*0.999))
        self.assertEqual(page.rotation, 0)

    def test_window_turns_a_sideways_scan_and_undo_turns_it_back(self):
        path = self.root/"sideways.pdf"
        scan(letter(), 90).save(path)
        self.assertTrue(self.w.open_path(path))
        self.w.read_scan(0)
        page = self.w.doc.pdf[0]
        self.assertEqual(page.rotation, 270)
        self.assertIn("Application", page.get_text())
        self.assertIn("upright", self.w.status.text())
        self.w.undo.click()
        page = self.w.doc.pdf[0]
        self.assertEqual(page.rotation, 0)
        self.assertNotIn("Application", page.get_text())


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(UprightTests):
        setattr(UprightTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
