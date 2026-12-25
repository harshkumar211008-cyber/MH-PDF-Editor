"""Printed forms that become fillable by themselves."""
from unittest.mock import patch
import unittest

import pymupdf as pdf

import autoform
from test_easy import EasyTests


def draw(rotation=0):
    doc = pdf.open()
    page = doc.new_page()
    def text(x, y, words, size=11):
        page.insert_text((x, y), words, fontsize=size)
    text(200, 50, "MEMBERSHIP APPLICATION", 15)
    page.draw_line((200, 54), (395, 54))                # An underlined heading.
    page.draw_line((40, 66), (555, 66), width=1.5)      # A divider.
    text(40, 95, "Full name:")
    page.draw_line((100, 97), (330, 97))
    text(345, 95, "Date:")
    page.draw_line((380, 97), (550, 97))
    text(40, 122, "Address: ______________________________________________")
    text(40, 146, "City ................................ PIN ................")
    text(40, 176, "PAN")
    for n in range(10):
        page.draw_rect((80+n*18, 162, 98+n*18, 182))
    text(40, 206, "Gender:")
    for x, name in ((100, "Male"), (170, "Female"), (250, "Other")):
        page.draw_rect((x, 197, x+10, 207))
        text(x+15, 206, name)
    page.insert_htmlbox((40, 238, 400, 260), "☐ I agree to the terms")
    across, down = [280, 300, 322, 344], [40, 200, 330]
    for y in across:
        page.draw_line((40, y), (330, y))
    for x in down:
        page.draw_line((x, 280), (x, 344))
    for x, y, words in ((45, 294, "Item"), (205, 294, "Quantity"), (45, 315, "Books"), (45, 337, "Pens")):
        text(x, y, words)
    page.draw_rect((40, 390, 555, 460))
    text(45, 402, "Reason for applying", 8)
    page.draw_rect((40, 480, 280, 500))
    text(40, 476, "E-mail", 9)
    text(40, 540, "This is a normal paragraph without any place to write.")
    text(40, 556, "Chapter one ................................ 12")
    page.draw_line((380, 640), (550, 640))
    text(430, 652, "Signature", 9)
    page.draw_line((40, 700), (555, 700))
    text(260, 715, "Page 1 of 1", 8)
    page.set_rotation(rotation)
    return doc


TEXTS = {"Full name", "Date", "Address", "City", "PIN", "PAN", "Quantity Books", "Quantity Pens", "Reason for applying", "E-mail", "Signature"}
TICKS = {"Male", "Female", "Other", "I agree to the terms"}


class AutoFormTests(EasyTests):
    def printed(self, rotation=0, pages=1):
        with draw(rotation) as doc:
            for _ in range(pages-1):
                with draw(rotation) as more:
                    doc.insert_pdf(more)
            doc.save(self.root/f"form{rotation}{pages}.pdf")
        self.w.open_path(self.root/f"form{rotation}{pages}.pdf")

    def test_every_place_is_found_and_nothing_else(self):
        for rotation in (0, 90, 180, 270):
            with self.subTest(rotation), draw() as plain, pdf.open() as doc:
                # The page is stored turned but shown upright, as many programs do.
                size = (595, 842) if rotation in (0, 180) else (842, 595)
                page = doc.new_page(width=size[0], height=size[1])
                page.show_pdf_page(page.rect, plain, 0, rotate=rotation)
                page.set_rotation(rotation)
                spots = autoform.find(doc[0])
                self.assertEqual({s.name for s in spots if s.kind == "Text field"}, TEXTS)
                self.assertEqual({s.name for s in spots if s.kind == "Checkbox"}, TICKS)
                self.assertEqual(len(spots), len(TEXTS)+len(TICKS))
                box, = [s.box for s in spots if s.letters == 10]
                for a, b in zip(box, (80, 162, 260, 182)):
                    self.assertAlmostEqual(a, b, delta=1.5)
                autoform.add(doc, [0])
                page = doc[0]
                shown = {w.field_name: (w.rect*page.rotation_matrix).normalize() for w in page.widgets()}
                for a, b in zip(shown["PAN"], (80, 162, 260, 182)):
                    self.assertAlmostEqual(a, b, delta=1.5)

    def test_sideways_page_is_left_alone(self):
        for rotation in (90, 180, 270):
            with draw(rotation) as doc:
                self.assertEqual(autoform.find(doc[0]), [])

    def test_ordinary_pages_stay_as_they_are(self):
        with pdf.open() as doc:
            page = doc.new_page()
            for n in range(20):
                page.insert_text((60, 80+n*22), "An ordinary line of a letter, without anything to fill in.")
            page.draw_line((60, 60), (535, 60))
            page.draw_rect((30, 30, 565, 812))
            self.assertEqual(autoform.find(page), [])
            self.assertEqual(autoform.add(doc, [0]), (0, 0, 0))

    def test_button_fills_undoes_and_does_not_repeat(self):
        self.printed()
        self.w.commands["Find fields"].click()
        fields = {f.field_name: f.xref for f in self.w.doc.page.widgets()}
        self.assertEqual(set(fields), TEXTS | TICKS)
        canvas = self.w.canvas
        at = lambda name: next(f for f in canvas.details(0)["fields"] if f[0] == fields[name])
        canvas.fill(0, at("Full name"))
        canvas.editor.insertPlainText("Asha Verma")
        self.assertTrue(canvas.finish_text())
        canvas.fill(0, at("PAN"))
        canvas.editor.insertPlainText("ABCDE1234FXYZ")
        self.assertEqual(canvas.editor.toPlainText(), "ABCDE1234F")
        self.assertTrue(canvas.finish_text())
        canvas.fill(0, at("Male"))
        values = {f.field_name: f.field_value for f in self.w.doc.page.widgets()}
        self.assertEqual((values["Full name"], values["PAN"]), ("Asha Verma", "ABCDE1234F"))
        self.assertNotIn(values["Male"], ("Off", "", False))
        self.assertEqual(values["Female"], "Off")
        self.w.error = lambda exc: self.assertIn("No places", str(exc))
        self.w.commands["Find fields"].click()
        self.assertEqual(len(list(self.w.doc.page.widgets())), len(fields), "existing fields must not be doubled")
        with pdf.open("pdf", self.w.doc.pdf.tobytes()) as copy:
            self.assertEqual(len(list(copy[0].widgets())), len(fields))
        for _ in range(4):
            self.w.undo.click()
        self.assertFalse(list(self.w.doc.page.widgets()))

    def test_letters_sit_in_their_boxes(self):
        with draw() as doc:
            autoform.add(doc, [0])
            page = doc[0]
            field = next(f for f in page.widgets() if f.field_name == "PAN")
            field.field_value = "ABCDE1234F"
            field.update()
            page = doc[0]
            centers = [(c["bbox"][0]+c["bbox"][2])/2 for b in page.get_text("rawdict", clip=pdf.Rect(78, 160, 262, 184))["blocks"]
                       for line in b["lines"] for s in line["spans"] for c in s["chars"] if c["c"].strip()]
            self.assertEqual(len(centers), 10)
            for n, x in enumerate(sorted(centers)):
                self.assertAlmostEqual(x, 89+n*18, delta=2.5)

    def test_many_pages_get_separate_names(self):
        self.printed(pages=3)
        def chosen(dialog):
            dialog.range.setText("1,3")
            dialog.accept()
            return dialog.result()
        with patch("studio.Sheet.exec", chosen):
            self.w.commands["Find fields"].click()
        counts = [len(list(page.widgets())) for page in self.w.doc.pdf]
        self.assertEqual(counts, [15, 0, 15])
        names = [f.field_name for page in self.w.doc.pdf for f in page.widgets()]
        self.assertEqual(len(names), len(set(names)))

    def test_page_with_nothing_explains(self):
        self.open(pages=1)
        said = []
        self.w.error = said.append
        self.w.commands["Find fields"].click()
        self.assertIn("No places to fill in", str(said[0]))
        self.assertFalse(self.w.doc.dirty)

    def test_field_can_be_deleted(self):
        self.printed()
        self.w.commands["Find fields"].click()
        first = next(self.w.doc.page.widgets())
        with patch("studio.Sheet.exec", return_value=2):
            self.w.edit_form_properties(first.xref)
        self.assertEqual(len(list(self.w.doc.page.widgets())), 14)
        self.w.undo.click()
        self.assertEqual(len(list(self.w.doc.page.widgets())), 15)


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(AutoFormTests):
        setattr(AutoFormTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
