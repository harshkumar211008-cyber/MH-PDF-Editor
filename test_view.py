"""Sharp pages at every zoom level, and typing that looks like the page."""
from unittest.mock import patch
import time
import unittest

import pymupdf as pdf
from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QColor, QImage, QPainter, QTextCursor
from PySide6.QtTest import QTest

import fonts
import paragraphs
import screenfont
from test_easy import EasyTests
from widgets import LEFT

CALIBRI = fonts.installed().get("calibri")
LINES = ["Payment for the goods described below is due within 30 days of the", "invoice date. Late payments may carry interest at the usual bank",
         "rate, and the supplier may hold further deliveries until it is paid."]


class ViewTests(EasyTests):
    def sample(self):
        path = self.root/"sample.pdf"
        with pdf.open() as doc:
            page = doc.new_page()
            page.draw_rect((0, 0, 595, 90), fill=(.07, .13, .25), color=None)
            page.insert_text((60, 55), "Quarterly Report", fontname="tibo", fontsize=32, color=(1, 1, 1))
            for n, text in enumerate(LINES):
                page.insert_text((60, 130+n*15), text, fontname="helv", fontsize=11.5)
            page.insert_text((60, 200), "Total: ", fontname="helv", fontsize=12)
            page.insert_text((60+pdf.get_text_length("Total: ", "helv", 12), 200), "Rs 12,500", fontname="hebo", fontsize=12, color=(.8, .1, .1))
            page.insert_text((60, 225), "Small print: goods once sold are not taken back.", fontname="tiro", fontsize=6)
            doc.save(path)
        self.w.open_path(path)
        QTest.qWait(60)
        return path

    def picture(self):
        image = self.w.canvas.grab().toImage()
        image.setDevicePixelRatio(1)
        return image

    def test_opens_at_full_size(self):
        self.sample()
        self.assertEqual(self.w.percent.text(), "100%")
        self.assertAlmostEqual(self.w.canvas.boxes[0].width(), 595*96/72, delta=1)

    def test_zoom_steps(self):
        self.sample()
        seen = []
        for _ in range(3):
            self.w.zoom_step(True)
            seen.append(self.w.percent.text())
        for _ in range(4):
            self.w.zoom_step(False)
        self.assertEqual((seen, self.w.percent.text()), (["110%", "125%", "150%"], "90%"))
        for _ in range(30):
            self.w.zoom_step(True)
        self.assertEqual(self.w.percent.text(), "1600%")

    def test_screen_is_as_sharp_as_the_page(self):
        path = self.sample()
        canvas, page = self.w.canvas, pdf.open(path)[0]
        for ratio in (1, 1.25, 1.5):
            with patch.object(type(canvas), "devicePixelRatioF", lambda self, r=ratio: r):
                for percent in (50, 75, 100, 133, 200, 400, 800, 1600):
                    self.w.fit, self.w.scale = None, percent/75
                    self.w.refresh()
                    scale = canvas.scale*ratio
                    # Paint a part of the canvas from an uneven position, as scrolling does.
                    clip = pdf.Rect(60, 118, 60+min(200, 900/scale), 118+min(45, 500/scale))
                    corner = canvas.to_widget(0, clip.x0, clip.y0)
                    area = QRect(int(corner.x())-7, int(corner.y())-5, int(clip.width*canvas.scale)+20, int(clip.height*canvas.scale)+16)
                    shown = QImage(int(area.width()*ratio), int(area.height()*ratio), QImage.Format.Format_RGB32)
                    shown.setDevicePixelRatio(ratio)
                    for _ in range(12):
                        shown.fill(QColor("white"))
                        p = QPainter(shown)
                        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                        p.translate(-area.x(), -area.y())

                        if not canvas.paint_page(p, 0, canvas.boxes[0].intersected(area), time.perf_counter()):
                            p.end()
                            break
                        p.end()
                    else:
                        self.fail("The page was never finished.")
                    shown.setDevicePixelRatio(1)
                    left = round((canvas.boxes[0].x()-area.x())*ratio)
                    top = round((canvas.boxes[0].y()-area.y())*ratio)
                    pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=clip, alpha=False)
                    ideal = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).convertToFormat(QImage.Format.Format_RGB32)
                    got = shown.copy(left+pix.x, top+pix.y, pix.width, pix.height)
                    wrong = sum(abs(got.pixelColor(x, y).lightness()-ideal.pixelColor(x, y).lightness()) > 40
                                for x in range(4, pix.width-4, 3) for y in range(4, pix.height-4, 3))
                    self.assertLess(wrong, 5, (ratio, percent))

    def test_typing_looks_like_the_page(self):
        self.sample()
        canvas, ratio = self.w.canvas, self.w.canvas.devicePixelRatioF()
        self.w.select("Edit")
        before = self.picture()
        for spot, size, count in (((100, 45), 32, 1), ((100, 140), 11.5, 1), ((80, 196), 12, 2), ((80, 223), 6, 1)):
            for percent in (100, 150):
                self.w.scale = percent/75
                self.w.refresh()
                before = self.picture()
                QTest.mouseClick(canvas, LEFT, pos=canvas.to_widget(0, *spot).toPoint())
                editor = canvas.editor
                self.assertTrue(canvas.under)
                self.assertFalse(editor.textCursor().hasSelection())
                self.assertIn("border:none", editor.styleSheet())
                self.assertEqual({round(look[1], 1) for _, look in canvas.editing["dressed"].values()}, {size})
                self.assertEqual(len({look[0] for _, look in canvas.editing["dressed"].values()}), count)
                editor.setCursorWidth(0)
                after = self.picture()
                area = canvas.area_of(0, canvas.editing["box"])
                area = QRect(int(area.x()*ratio), int(area.y()*ratio), int(area.width()*ratio), int(area.height()*ratio))
                # Compare the ink of small blocks, which allows a shift of a pixel.
                def ink(image, x, y):
                    return sum(image.pixelColor(x+i, y+j).lightness() for i in range(0, 12, 2) for j in range(0, 12, 2))/36
                off = [abs(ink(before, x, y)-ink(after, x, y)) for x in range(area.left(), area.right()-12, 12) for y in range(area.top(), area.bottom()-12, 12)]
                self.assertLess(sum(off)/max(1, len(off)), 22, (spot, percent))
                canvas.finish_text()
        self.assertFalse(self.w.doc.dirty)
        self.assertFalse(canvas.under)

    def test_typed_words_keep_the_style_beside_them(self):
        self.sample()
        self.w.select("Edit")
        canvas = self.w.canvas
        QTest.mouseClick(canvas, LEFT, pos=canvas.to_widget(0, 120, 196).toPoint())
        canvas.editor.moveCursor(QTextCursor.MoveOperation.End)
        canvas.editor.insertPlainText(" only")
        self.assertTrue(canvas.finish_text())
        spans = [s for b in self.w.doc.pdf[0].get_text("dict")["blocks"] for line in b.get("lines", []) for s in line["spans"] if "only" in s["text"]]
        self.assertEqual((spans[0]["font"], round(spans[0]["size"]), spans[0]["color"]), ("Helvetica-Bold", 12, 0xcc1a1a))

    def test_undo_and_redo_while_typing(self):
        self.sample()
        self.w.select("Edit")
        canvas = self.w.canvas
        QTest.mouseClick(canvas, LEFT, pos=canvas.to_widget(0, 120, 196).toPoint())
        editor = canvas.editor
        editor.moveCursor(QTextCursor.MoveOperation.End)
        looks = canvas.runs()
        for letter in " Zebra ok":
            editor.insertPlainText(letter)
        seen = [editor.toPlainText()]
        for _ in range(4):
            editor.undo()
            seen.append(editor.toPlainText())
        start = "Total: Rs 12,500"
        self.assertEqual(seen, [start+" Zebra ok", start+" Zebra ", start+" Zebra", start+" ", start])
        self.assertEqual(canvas.runs(), looks)
        for _ in range(4):
            editor.redo()
        self.assertEqual(editor.toPlainText(), start+" Zebra ok")
        self.assertTrue(canvas.finish_text())
        spans = [s for b in self.w.doc.pdf[0].get_text("dict")["blocks"] for line in b.get("lines", []) for s in line["spans"] if "Zebra" in s["text"]]
        self.assertEqual((spans[0]["font"], spans[0]["color"]), ("Helvetica-Bold", 0xcc1a1a))

    def spans(self, page):
        return [s for b in page.get_text("dict")["blocks"] for line in b.get("lines", []) for s in line["spans"] if s["text"].strip()]

    @unittest.skipUnless(CALIBRI, "Calibri is not installed")
    def test_only_letters_the_font_lacks_change_font(self):
        with pdf.open() as doc:
            page = doc.new_page()
            page.insert_font("F1", fontfile=CALIBRI)
            page.insert_text((60, 90), "Invoice total is due", fontname="F1", fontsize=15)
            doc.subset_fonts()
            data = doc.tobytes(garbage=3)
        with patch.object(fonts, "installed", lambda real=fonts.installed(): {k: v for k, v in real.items() if "calibri" not in k}):
            doc = pdf.open("pdf", data)
            page = doc[0]
            self.assertFalse(paragraphs.rewrite(doc, page, paragraphs.items(page)[0], "Invoice total is due QX"))
        fonts_used = {s["text"].strip(): s["font"] for s in self.spans(doc[0])}
        self.assertIn("Calibri", fonts_used["Invoice total is due"])
        self.assertNotIn("Calibri", fonts_used["QX"])
        self.assertEqual(doc[0].get_text().strip(), "Invoice total is due QX")

    def test_hindi_added_to_a_line_leaves_its_letters_and_place_alone(self):
        for turn in (0, 90):
            with pdf.open() as made:
                made.new_page().insert_text((100, 500), "Plain words here", fontsize=16, fontname="tiro", rotate=turn)
                made[0].set_rotation(turn)
                doc = pdf.open("pdf", made.tobytes())
                page = doc[0]
                before = self.spans(page)[0]
                paragraphs.rewrite(doc, page, paragraphs.items(page)[0], "Plain words here नमस्ते")
                after = next(s for s in self.spans(doc[0]) if "Plain" in s["text"])
                self.assertEqual(round(after["size"]), 16)
                self.assertIn("Plain words here", doc[0].get_text())
                self.assertTrue("Times" in after["font"] or "Nimbus" in after["font"], after["font"])
                for a, b in zip(before["origin"], after["origin"]):
                    self.assertAlmostEqual(a, b, delta=.6)
                # A second change still finds the font.
                doc = pdf.open("pdf", doc.tobytes(garbage=3))
                item = next(i for i in paragraphs.items(doc[0]) if "Plain" in i["text"])
                if not paragraphs.unreadable(item):
                    paragraphs.rewrite(doc, doc[0], item, "Plain new words")
                    self.assertIn("Times", self.spans(doc[0])[0]["font"])

    def test_sideways_text_is_edited(self):
        with pdf.open() as made:
            made.new_page().insert_text((100, 300), "Sideways words", fontsize=16, fontname="tiro", color=(0, 0, .8))
            made[0].set_rotation(90)
            made.save(self.root/"side.pdf")
        self.w.open_path(self.root/"side.pdf")
        self.w.select("Edit")
        canvas = self.w.canvas
        spot = pdf.Point(130, 296)*self.w.doc.pdf[0].rotation_matrix
        QTest.mouseClick(canvas, LEFT, pos=canvas.to_widget(0, *spot).toPoint())
        canvas.editor.moveCursor(QTextCursor.MoveOperation.End)
        canvas.editor.insertPlainText(" added")
        self.assertTrue(canvas.finish_text())
        span = self.spans(self.w.doc.pdf[0])[0]
        self.assertEqual((span["text"].strip(), round(span["size"]), span["color"]), ("Sideways words added", 16, 0xcc))
        self.assertIn("Times", span["font"])

    def test_wrongly_stored_hindi_is_left_alone(self):
        with pdf.open() as made:
            made.new_page().insert_htmlbox((60, 80, 400, 200), "<p style='font-size:18px'>नमस्ते दुनिया, यह परीक्षण है</p>")
            made.save(self.root/"hindi.pdf")
        self.w.open_path(self.root/"hindi.pdf")
        page = self.w.doc.pdf[0]
        item = paragraphs.items(page)[0]
        self.assertTrue(paragraphs.unreadable(item))
        with patch("main.QMessageBox.information") as told:
            self.w.edit_paragraph(0, item)
        self.assertTrue(told.called)
        self.assertIsNone(self.w.canvas.editor)
        with self.assertRaises(ValueError):
            paragraphs.rewrite(self.w.doc.pdf, page, item, item["text"]+" नया")

    def test_double_click_edits_directly(self):
        self.sample()
        canvas = self.w.canvas
        spot = canvas.to_widget(0, 100, 140).toPoint()
        QTest.mouseDClick(canvas, LEFT, pos=spot)
        self.assertTrue(canvas.editor.toPlainText().startswith("Payment"))
        canvas.finish_text()

    def test_added_text_is_edited_without_a_box(self):
        self.sample()
        canvas = self.w.canvas
        self.w.new_text(0, QPointF(100, 400))
        canvas.editor.insertPlainText("My own words")
        canvas.finish_text()
        flags = [a.flags for a in self.w.doc.pdf[0].annots()]
        rev = self.w.doc.rev
        self.w.edit_selected()
        self.assertTrue(canvas.under)
        canvas.finish_text()
        self.assertEqual([a.flags for a in self.w.doc.pdf[0].annots()], flags)
        self.assertEqual(self.w.doc.rev, rev)

    @unittest.skipUnless(CALIBRI, "Calibri is not installed")
    def test_trimmed_font_is_kept_when_it_is_not_installed(self):
        with pdf.open() as doc:
            page = doc.new_page()
            page.insert_font("F1", fontfile=CALIBRI)
            page.insert_text((60, 90), "Total of invoice: Rs 12,500 for Quality goods (net)", fontname="F1", fontsize=15)
            doc.subset_fonts()
            data = doc.tobytes(garbage=3)
        with patch.object(fonts, "installed", lambda: {}):
            for text in ("Total: Rs 25,100 for good Quality (net)", "Quality goods for Rs 5,000 (total)"):
                doc = pdf.open("pdf", data)
                page = doc[0]
                self.assertTrue(paragraphs.rewrite(doc, page, paragraphs.items(page)[0], text))
                data = doc.tobytes(garbage=3)
                page = pdf.open("pdf", data)[0]
                self.assertEqual(page.get_text().strip(), text)
                self.assertTrue(all("Calibri" in f[3] for f in page.get_fonts(full=True)))

    def test_screen_letters_are_as_wide_as_in_the_pdf(self):
        from PySide6.QtGui import QFont, QFontMetricsF
        text = "Invoice total: 12,500 for Quality goods"
        for code in ("helv", "hebo", "heit", "tiro", "tibo", "cour"):
            font = QFont(screenfont.family(code=code))
            font.setPixelSize(48)
            font.setKerning(False)
            font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            self.assertAlmostEqual(QFontMetricsF(font).horizontalAdvance(text)/pdf.get_text_length(text, code, 48), 1, delta=.004)


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ViewTests):
        setattr(ViewTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
