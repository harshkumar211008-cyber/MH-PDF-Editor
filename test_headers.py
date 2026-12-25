"""Headers and footers: placing, changing, removing, and staying removable after other edits."""
from unittest.mock import patch
import unittest

import pymupdf as pdf

import headers
import paragraphs
from test_easy import EasyTests


def words(page):
    turn = page.rotation_matrix
    return {w[4]: (pdf.Rect(w[:4])*turn).normalize() for w in page.get_text("words")}


def settings(**changes):
    return {**headers.DEFAULT, "texts": {"top left": "[file]", "top right": "Confidential", "bottom center": "Page [page] of [pages]"}, **changes}


class HeaderTests(unittest.TestCase):
    def document(self, pages=3):
        doc = pdf.open()
        for n in range(pages):
            doc.new_page().insert_text((60, 200), f"Body {n+1}", fontsize=14)
        return pdf.open("pdf", doc.tobytes())

    def test_places_and_numbers(self):
        doc = self.document()
        headers.apply(doc, settings(first=5, margin=10), "Report")
        for n in range(3):
            found, edge = words(doc[n]), 10*72/25.4
            self.assertIn(f"Page {n+5} of 7", doc[n].get_text())
            self.assertAlmostEqual(found["Report"].x0, edge, delta=1.5)
            self.assertAlmostEqual(found["Confidential"].x1, 595-edge, delta=1.5)
            self.assertLess(found["Report"].y1, edge+16)
            self.assertAlmostEqual((found["Page"].x0+found["7"].x1)/2, 595/2, delta=2)
            self.assertGreater(found["Page"].y1, 842-edge-6)

    def test_rotated_and_cropped_pages(self):
        for turn in (0, 90, 180, 270):
            for crop in (None, (30, 40, 500, 700)):
                with self.subTest(turn=turn, crop=crop):
                    doc = self.document(1)
                    if crop:
                        doc[0].set_cropbox(pdf.Rect(crop))
                    doc[0].set_rotation(turn)
                    headers.apply(doc, settings(), "Report")
                    page, edge = doc[0], 10*72/25.4
                    found = words(page)
                    self.assertAlmostEqual(found["Report"].x0, edge, delta=1.5)
                    self.assertLess(found["Report"].y1, edge+16)
                    self.assertAlmostEqual(found["Confidential"].x1, page.rect.width-edge, delta=1.5)
                    self.assertGreater(found["Page"].y1, page.rect.height-edge-6)
                    self.assertGreater(found["Report"].width, found["Report"].height)

    def test_change_and_remove_leave_the_page_as_it_was(self):
        doc = self.document()
        before = [page.get_pixmap().samples for page in doc]
        headers.apply(doc, settings(line=True), "Report")
        self.assertNotEqual(before[0], doc[0].get_pixmap().samples)
        doc = pdf.open("pdf", doc.tobytes(garbage=3, deflate=True))
        self.assertEqual(headers.saved(doc)["texts"]["top right"], "Confidential")
        headers.apply(doc, settings(texts={"bottom right": "[page]"}), "Report")
        self.assertNotIn("Confidential", doc[0].get_text())
        self.assertTrue(headers.remove(doc))
        self.assertIsNone(headers.saved(doc))
        self.assertEqual(before, [page.get_pixmap().samples for page in doc])

    def test_removable_after_the_page_text_was_edited(self):
        doc = self.document(1)
        headers.apply(doc, settings(line=True), "Report")
        page = doc[0]
        item = next(i for i in paragraphs.items(page) if i["text"] == "Body 1")
        paragraphs.rewrite(doc, page, item, "Body changed")
        doc = pdf.open("pdf", doc.tobytes(garbage=3, deflate=True))
        self.assertTrue(headers.remove(doc))
        self.assertEqual(doc[0].get_text().split(), ["Body", "changed"])

    def test_chosen_pages(self):
        doc = self.document(5)
        headers.apply(doc, settings(pages="1-3", skip=True), "Report")
        self.assertEqual(["Page" in page.get_text() for page in doc], [False, True, True, False, False])
        with self.assertRaises(ValueError):
            headers.apply(doc, settings(texts={}), "Report")

    def test_hindi(self):
        doc = self.document(1)
        headers.apply(doc, settings(texts={"top center": "गोपनीय दस्तावेज़"}), "Report")
        self.assertIn("ग", doc[0].get_text())
        self.assertTrue(headers.remove(doc))
        self.assertEqual(doc[0].get_text().split(), ["Body", "1"])


class WindowTests(EasyTests):
    def test_window_adds_changes_removes_and_undoes(self):
        self.open("letter.pdf", pages=3)
        def add(dialog):
            dialog.fields["top left"].setText("Draft ")
            dialog.active = dialog.fields["top left"]
            dialog.insert("[file]")
            dialog.accept()
            return dialog.result()
        with patch.object(headers.HeaderDialog, "exec", add):
            self.w.header_footer()
        self.assertIn("Draft letter", self.w.doc.pdf[2].get_text())
        self.assertIn("Page 3 of 3", self.w.doc.pdf[2].get_text())
        def drop(dialog):
            self.assertEqual(dialog.fields["top left"].text(), "Draft [file]")
            dialog.drop()
            return dialog.result()
        with patch.object(headers.HeaderDialog, "exec", drop):
            self.w.header_footer()
        self.assertNotIn("Draft", self.w.doc.pdf[0].get_text())
        self.w.travel()
        self.assertIn("Draft letter", self.w.doc.pdf[0].get_text())
        self.assertTrue(headers.saved(self.w.doc.pdf))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_"):
        setattr(WindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
