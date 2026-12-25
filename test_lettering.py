"""Changing words inside pictures: the new words must look like the old ones, also while typing."""
import unittest

import pymupdf as pdf
from PySide6.QtGui import QTextCharFormat, QTextCursor
from PySide6.QtTest import QTest

import fonts
import lettering
import paragraphs
from operations import recognize
from test_easy import EasyTests

LINES = [(100, [("calibri", "or a printed copy. ", 9, 1, 0), ("calibri", "It should be used with verification", 9, 0, 0)]),
         (111, [("calibri", "authentication, or scanning of the code", 9, 0, 0)]),
         (150, [("arial", "Library ", 10, 1, 0xc0103a), ("arial", "services stay open on Sunday", 10, 0, 0)]),
         (190, [("timesnewroman", "Customer Name: Asha Verma", 14, 0, 0)])]


def card(layer=None, dpi=220, wrong=None):
    """A page that is one picture. layer=(size, shift) adds a text layer with a wrong size and height, as some readers make."""
    source, places = pdf.open(), []
    page = source.new_page(width=300, height=220)
    page.draw_rect((54, 89, 260, 115), color=(.75, .06, .23), width=.8)
    for y, parts in LINES:
        x = 60
        for name, text, size, bold, color in parts:
            font = pdf.Font(fontfile=fonts.installed()[name+"bold"*bold])
            writer = pdf.TextWriter(page.rect)
            writer.append((x, y), text, font=font, fontsize=size)
            writer.write_text(page, color=[(color >> shift & 255)/255 for shift in (16, 8, 0)])
            for word in text.split():
                places.append((x, y, word, font.text_length(word, size)))
                x += font.text_length(word+" ", size)
    doc = pdf.open()
    result = doc.new_page(width=300, height=220)
    result.insert_image(result.rect, stream=page.get_pixmap(dpi=dpi).tobytes("jpg", jpg_quality=88))
    if layer:
        size, shift = layer
        for x, y, word, wide in places:
            point = pdf.Point(x, y+shift)
            read = (wrong or {}).get(word, word)       # A word the reader got wrong.
            result.insert_text(point, read+" ", fontsize=size, render_mode=3, morph=(point, pdf.Matrix(wide/pdf.get_text_length(read, "helv", size), 1)))
    else:
        recognize(result, "eng")
    return doc


def line(page, text):
    return next(i for i in paragraphs.items(page) if text in i["text"])


class LetteringTests(EasyTests):
    def test_fonts_sizes_bold_and_colors_are_measured(self):
        page = card()[0]
        look = paragraphs.scan_look(page, line(page, "printed"))
        self.assertAlmostEqual(look["size"], 9, delta=.3)
        self.assertAlmostEqual(look["y"], 100, delta=.7)
        self.assertEqual([w["name"] for w in look["words"][2:6]], ["calibribold", "calibribold", "calibri", "calibri"])
        look = paragraphs.scan_look(page, line(page, "services"))
        self.assertEqual([w["name"] for w in look["words"][:2]], ["arialbold", "arial"])
        red, _, blue = look["words"][0]["ink"]
        self.assertGreater(red, blue+80)
        self.assertLess(sum(look["words"][1]["ink"]), 90)
        self.assertEqual(paragraphs.scan_look(page, line(page, "Customer"))["words"][0]["name"], "timesnewroman")

    def test_a_wrong_text_layer_does_not_matter(self):
        page = card((17, 6))[0]
        for text, size, y, name in (("printed", 9, 100, "calibribold"), ("scanning", 9, 111, "calibri"), ("Customer", 14, 190, "timesnewroman")):
            item = line(page, text)
            self.assertTrue(item["scan"])
            self.assertGreater(item["size"], size*1.2 if size < 14 else 10)
            look = paragraphs.scan_look(page, item)
            self.assertAlmostEqual(look["size"], size, delta=.4)
            self.assertAlmostEqual(look["y"], y, delta=.8)
            self.assertEqual(look["words"][0]["name"], name)

    def hindi(self, name="nirmala", english="MALE"):
        """A page that is one picture with a Hindi line."""
        source = pdf.open()
        page, x, parts = source.new_page(width=300, height=120), 30, []
        for word in ("नाम:", "आशा", "वर्मा", "प्रमाण", english):
            font = name if lettering.SHAPED.search(word) else "arial"
            parts.append((x, 60, word, font, 12, 0x203070))
            x += lettering.measure(font, word)[0]*12+4
        lettering.print_words(page, parts)
        doc = pdf.open()
        result = doc.new_page(width=300, height=120)
        result.insert_image(result.rect, stream=page.get_pixmap(dpi=250).tobytes("jpg", jpg_quality=88))
        recognize(result, "hin+eng")
        return doc

    def test_hindi_words_are_read_and_matched(self):
        for name in ("nirmala", "nirmalabold", "notoserifdevanagari"):
            page = self.hindi(name)[0]
            item = line(page, "आशा")
            self.assertIn("नाम: आशा वर्मा प्रमाण", item["text"], "no spaces inside words")
            look = paragraphs.scan_look(page, item)
            self.assertEqual({w["name"] for w in look["words"][:4]}, {name})
            self.assertAlmostEqual(look["size"], 12, delta=.5)
            self.assertAlmostEqual(look["y"], 60, delta=.8)

    def test_hindi_words_change_and_stay_one_line(self):
        doc = self.hindi()
        page = doc[0]
        for old, new in (("आशा", "रवि कुमार"), ("वर्मा", "शर्मा"), ("प्रमाण", "SHARMA")):
            item = line(page, "नाम")
            paragraphs.rewrite(doc, page, item, item["text"].replace(old, new))
        text = line(page, "नाम")["text"]
        self.assertTrue(text.startswith("नाम: रवि कुमार शर्मा SHARMA"), text)
        self.assertTrue(page.search_for("कुमार"))
        # Reading only the picture proves that it shows the new words and no rest of the old ones.
        again = pdf.open()
        copy = again.new_page(width=300, height=120)
        copy.insert_image(copy.rect, stream=page.get_pixmap(dpi=250).tobytes("png"))
        recognize(copy, "hin+eng")
        self.assertTrue(line(copy, "नाम")["text"].startswith("नाम: रवि कुमार शर्मा SHARMA"), line(copy, "नाम")["text"])
        self.assertLess(len(doc.tobytes(garbage=3, deflate=True)), 90000)

    def test_words_on_turned_and_cropped_pages(self):
        for turn in (90, 180, 270):
            doc = pdf.open()
            page = doc.new_page(width=300, height=220)
            page.set_rotation(turn)
            flat = pdf.open()
            upright = flat.new_page(width=page.rect.width, height=page.rect.height)
            box = pdf.Rect(20, 60, 60, 80)
            lettering.print_words(page, [(20, 75, "Test", "arial", 12, 0)])
            lettering.print_words(upright, [(20, 75, "Test", "arial", 12, 0)])
            ink = [sum(v < 128 for v in p.get_pixmap(dpi=100, clip=box, colorspace=pdf.csGRAY).samples) for p in (page, upright)]
            self.assertGreater(ink[1], 50)
            self.assertAlmostEqual(ink[0], ink[1], delta=ink[1]*.25)
        doc = card((17, 6))
        page = doc[0]
        page.set_cropbox(pdf.Rect(30, 40, 300, 220))
        item = line(page, "Customer")
        paragraphs.rewrite(doc, page, item, item["text"].replace("Asha", "Ravi"))
        look = paragraphs.scan_look(page, line(page, "Ravi"))
        self.assertAlmostEqual(look["y"], 150, delta=.8)

    def picture(self):
        self.w.canvas.repaint()
        image = self.w.canvas.grab().toImage()
        return image

    def test_words_that_were_read_wrongly_are_marked(self):
        page = card((9, 0))[0]
        for item in paragraphs.items(page):
            self.assertEqual(paragraphs.unsure(paragraphs.scan_look(page, item)), set(), item["text"])
        path = self.root/"misread.pdf"
        with card((14, 0), wrong={"Asha": "Ash", "Library": "Lbrary"}) as doc:
            doc.save(path)
        self.w.open_path(path)
        self.w.select("Edit")
        QTest.qWait(150)
        canvas = self.w.canvas
        before = self.picture()
        self.w.edit_span(0, line(self.w.doc.pdf[0], "Customer"))
        self.assertEqual(canvas.editing["unsure"], {2})
        self.assertIn("wavy red line", self.w.status.text())
        after = self.picture()
        red = sum(after.pixelColor(x, y).red()-after.pixelColor(x, y).green() > 50 and before.pixelColor(x, y) != after.pixelColor(x, y)
                  for x in range(after.width()) for y in range(after.height()))
        self.assertGreater(red, 10, "the doubtful word gets a wavy line")
        # Typing the word again takes the line away.
        editor = canvas.editor
        at = editor.toPlainText().index("Ash")
        cursor = editor.textCursor()
        cursor.setPosition(at)
        cursor.setPosition(at+3, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        editor.insertPlainText("Asha")
        QTest.qWait(50)
        cursor = editor.textCursor()
        for n in range(len(editor.toPlainText())):
            cursor.setPosition(n)
            cursor.setPosition(n+1, QTextCursor.MoveMode.KeepAnchor)
            self.assertNotEqual(cursor.charFormat().underlineStyle(), QTextCharFormat.UnderlineStyle.WaveUnderline)
        canvas.finish_text()
        self.assertIn("Customer Name: Asha Verma", " ".join(self.w.doc.pdf[0].get_text().split()))

    def test_typing_shows_the_words_as_they_are(self):
        path = self.root/"card.pdf"
        with card((17, 6)) as doc:
            doc.save(path)
        self.w.open_path(path)
        self.w.select("Edit")
        QTest.qWait(150)
        canvas = self.w.canvas
        item = line(self.w.doc.pdf[0], "Customer")
        before = self.picture()
        self.w.edit_span(0, item)
        canvas.editor.setCursorWidth(0)
        after = self.picture()
        changed = sum(before.pixel(x, y) != after.pixel(x, y) for x in range(0, before.width(), 2) for y in range(0, before.height(), 2))
        self.assertLess(changed, 60, "opening a line must not change how it looks")
        # A new word gets the look of the word it replaces.
        editor = canvas.editor
        start = editor.toPlainText().index("Asha")
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start+4, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        QTest.keyClicks(editor, "Ravi")
        size = editor.textCursor().charFormat().font().pointSizeF()*editor.logicalDpiY()/72/canvas.scale
        self.assertAlmostEqual(size, 14, delta=.5)
        editor.undo()
        editor.undo()
        self.assertIn("Asha", editor.toPlainText())
        editor.redo()
        editor.redo()
        self.assertTrue(canvas.finish_text())
        page = self.w.doc.pdf[0]
        self.assertIn("Ravi", page.get_text())
        self.assertNotIn("Asha", page.get_text())
        # Reading the page again finds one line in the same print.
        item = line(page, "Ravi")
        self.assertEqual(item["text"].split(), ["Customer", "Name:", "Ravi", "Verma"])
        look = paragraphs.scan_look(page, item)
        self.assertAlmostEqual(look["size"], 14, delta=.4)
        self.assertAlmostEqual(look["y"], 190, delta=.8)
        self.assertEqual({w["name"] for w in look["words"]}, {"timesnewroman"})
        self.assertLess(len(self.w.doc.pdf.tobytes(garbage=3, deflate=True)), path.stat().st_size+20000)

    def test_opening_and_leaving_changes_nothing(self):
        path = self.root/"card.pdf"
        with card((17, 6)) as doc:
            doc.save(path)
        self.w.open_path(path)
        self.w.edit_span(0, line(self.w.doc.pdf[0], "services"))
        self.assertTrue(self.w.canvas.finish_text())
        self.assertFalse(self.w.doc.dirty)

    def test_words_after_a_shorter_word_move_closer(self):
        doc = card((17, 6))
        page = doc[0]
        item = line(page, "scanning")
        old = {w[0]: w[1].x0 for w in paragraphs.scan_words(item)}
        paragraphs.rewrite(doc, page, item, item["text"].replace("scanning", "use"))
        new = {w[4]: w[0] for w in page.get_text("words")}
        self.assertLess(new["of"], old["of"]-10)
        self.assertAlmostEqual(new["authentication,"], old["authentication,"], delta=.5)


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(LetteringTests):
        setattr(LetteringTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
