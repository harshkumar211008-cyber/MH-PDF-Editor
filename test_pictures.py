"""Changing pictures that are already part of a page."""
from unittest.mock import patch
import unittest

import pymupdf as pdf
from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest

import pictures
from test_easy import EasyTests
from widgets import LEFT


def plain(color, w=80, h=40):
    pix = pdf.Pixmap(pdf.csRGB, (0, 0, w, h))
    pix.set_rect(pix.irect, color)
    return pix.tobytes("png")


def sample(turn=0):
    doc = pdf.open()
    for _ in range(2):
        page = doc.new_page()
        page.insert_text((60, 300), "Words over a picture", fontsize=14)
        first = page.insert_image((50, 50, 210, 130), stream=plain((200, 0, 0)))
        page.insert_image((300, 50, 460, 130), xref=first)
        page.insert_text((60, 100), "On top", fontsize=14)
    doc = pdf.open("pdf", doc.tobytes(garbage=3))
    for page in doc:
        page.set_rotation(turn)
    return doc


def color(page, x, y):
    return page.get_pixmap().pixel(x, y)


class PictureTests(unittest.TestCase):
    def test_replace_only_one_place_and_keep_text_on_top(self):
        doc = sample()
        page = doc[0]
        pictures.replace(page, pictures.at(page, 60, 60), plain((0, 0, 200)))
        self.assertEqual(color(page, 130, 60), (0, 0, 200))
        self.assertEqual(color(page, 380, 60), (200, 0, 0))
        self.assertEqual(color(doc[1], 130, 60), (200, 0, 0))
        self.assertIn("On top", page.get_text())
        words = page.get_pixmap(clip=(60, 88, 110, 104))
        self.assertGreater(sum(sum(words.pixel(x, y)) < 60 for x in range(words.width) for y in range(words.height)), 10)
        self.assertEqual(pdf.open("pdf", doc.tobytes(garbage=4))[0].get_pixmap().samples, page.get_pixmap().samples)

    def test_new_picture_keeps_its_proportions(self):
        doc = sample()
        page = doc[0]
        pictures.replace(page, pictures.at(page, 310, 60), plain((0, 0, 200), 50, 50))
        self.assertEqual(color(page, 380, 90), (0, 0, 200))
        self.assertEqual(color(page, 310, 90), (255, 255, 255))
        self.assertEqual(color(page, 130, 60), (200, 0, 0))

    def test_remove_second_copy(self):
        doc = sample()
        page = doc[0]
        pictures.remove(page, pictures.at(page, 310, 60))
        self.assertEqual(color(page, 380, 60), (255, 255, 255))
        self.assertEqual(color(page, 130, 60), (200, 0, 0))

    def test_turned_picture_is_refused_and_unchanged(self):
        page = sample(90)[0]
        item = pictures.listing(page)[0]
        before = page.get_pixmap().samples
        with self.assertRaises(ValueError):
            pictures.replace(page, item, plain((0, 0, 200)))
        self.assertEqual(page.get_pixmap().samples, before)

    def test_full_page_scan_is_not_a_picture_to_edit(self):
        with pdf.open() as doc:
            page = doc.new_page()
            page.insert_image(page.rect, stream=plain((200, 200, 200)))
            self.assertIsNone(pictures.at(page, 100, 100))


class WindowTests(EasyTests):
    def test_click_move_and_undo(self):
        path = self.root/"pictures.pdf"
        sample().save(path)
        self.w.open_path(path)
        QTest.qWait(150)
        self.w.select("Edit")
        QTest.mouseMove(self.w.canvas, self.at(400, 90))
        with patch.object(self.w, "picture_menu") as menu:
            QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(400, 90))
        index, item, _ = menu.call_args[0]
        self.w.picture_menu(index, item, QPoint(0, 0))
        QTest.qWait(30)
        for shown in self.app.topLevelWidgets():
            if shown.inherits("QMenu") and shown.isVisible():
                shown.close()
        self.w.lift_picture(index, item)
        self.assertEqual(len(self.items()), 1)
        self.drag((400, 90), (400, 490))
        page = self.w.doc.pdf[0]
        self.assertEqual(color(page, 380, 60), (255, 255, 255))
        self.assertEqual(color(page, 380, 490), (200, 0, 0))
        self.w.undo.click()
        self.w.undo.click()
        self.assertEqual(color(self.w.doc.pdf[0], 380, 60), (200, 0, 0))
        new = self.root/"new.png"
        new.write_bytes(plain((0, 0, 200)))
        self.w.replace_picture(0, pictures.at(self.w.doc.pdf[0], 60, 60), str(new))
        self.assertEqual(color(self.w.doc.pdf[0], 130, 60), (0, 0, 200))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_"):
        setattr(WindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
