"""Archive copies (PDF/A-2b): complete, unchanged to the eye, searchable, and valid."""
from pathlib import Path
from unittest.mock import patch
import shutil
import subprocess
import unittest

import pymupdf as pdf
from PySide6.QtWidgets import QMessageBox, QProgressDialog

import archive
import fonts
import screenfont
from test_easy import EasyTests

VERA = Path(__file__).resolve().parent.parent/"analysis"/"tools"/"verapdf"/"bin"
GRADIENT = "<</ShadingType 2/ColorSpace/{0}/Coords[50 0 300 0]/Function<</FunctionType 2/Domain[0 1]/C0[{1}]/C1[{2}]/N 1>>/Extend[true true]>>"


def add(doc, text, stream=None):
    xref = doc.get_new_xref()
    doc.update_object(xref, text)
    if stream is not None:
        doc.update_stream(xref, stream, new=True)
    return xref


def everyday(doc):
    page = doc.new_page()
    page.insert_text((60, 100), "Marked words to read é", fontsize=16)
    page.draw_rect((60, 500, 200, 600), fill=(1, .2, 0, .1), color=(0, 1, 1, 0))
    page.insert_text((60, 640), "Printed in cyan", color=(1, 0, 0, 0), fontsize=20)
    page.add_highlight_annot((60, 85, 200, 105))
    page.add_freetext_annot((60, 200, 300, 240), "Typed box", fontsize=14)
    field = pdf.Widget()
    field.field_type, field.field_name, field.rect, field.field_value = pdf.PDF_WIDGET_TYPE_TEXT, "name", pdf.Rect(60, 300, 260, 325), "Ravi"
    page.add_widget(field)
    page.insert_link({"kind": pdf.LINK_URI, "from": pdf.Rect(60, 400, 200, 420), "uri": "https://example.com/?a=1&b=2"})
    doc.new_page(width=500, height=700).insert_text((90, 120), "Turned page", fontsize=30)
    doc[1].set_cropbox(pdf.Rect(40, 60, 460, 600))
    doc[1].set_rotation(90)
    doc[0].insert_link({"kind": pdf.LINK_GOTO, "from": pdf.Rect(60, 440, 200, 460), "page": 1, "to": pdf.Point(0, 10)})
    doc.set_toc([[1, "First & <best>", 1], [2, "दूसरा", 2]])
    doc.set_metadata({"title": "A <title> & more", "author": "नाम", "creationDate": "D:20250102030405+05'30'"})
    doc.embfile_add("notes.txt", b"hello")


def trimmed(doc):
    """Like the PDFs that Word and browsers make: a font with only the used letters and no letter names."""
    page = doc.new_page()
    page.insert_font("F1", fontfile=fonts.installed()["arial"])
    page.insert_text((60, 90), "Invoice total is due today", fontname="F1", fontsize=15)
    doc.subset_fonts()


def drawn_font(doc):
    page = doc.new_page()
    glyph = add(doc, "<</Length 0>>", b"600 0 0 0 500 700 d1 0 0 500 700 re f")
    font = add(doc, f"<</Type/Font/Subtype/Type3/FontBBox[0 0 600 700]/FontMatrix[.001 0 0 .001 0 0]/FirstChar 65/LastChar 65/Widths[600]"
                    f"/CharProcs<</A {glyph} 0 R>>/Encoding<</Differences[65/A]>>/Resources<<>>>>")
    body = add(doc, "<</Length 0>>", b"BT /T 40 Tf 50 400 Td (AAA) Tj ET")
    doc.xref_set_key(page.xref, "Contents", f"{body} 0 R")
    doc.xref_set_key(page.xref, "Resources", f"<</Font<</T {font} 0 R>>>>")


def ink_gradient(doc):
    page = doc.new_page()
    shade = add(doc, GRADIENT.format("DeviceCMYK", "1 0 0 0", "0 0 1 0"))
    body = add(doc, "<</Length 0>>", b"q 50 500 250 200 re W n /S sh Q")
    doc.xref_set_key(page.xref, "Contents", f"{body} 0 R")
    doc.xref_set_key(page.xref, "Resources", f"<</Shading<</S {shade} 0 R>>>>")


def hindi(doc):
    doc.new_page().insert_htmlbox((60, 60, 500, 300), "<h2>नमस्ते दुनिया</h2><p>₹ 500 <b>bold</b></p>")


SAMPLES = {f.__name__: f for f in (everyday, trimmed, drawn_font, ink_gradient, hindi)}


class ArchiveTests(EasyTests):
    def archived(self, name):
        with pdf.open() as made:
            SAMPLES[name](made)
            made.save(self.root/f"{name}.pdf")
        self.source = pdf.open("pdf", (self.root/f"{name}.pdf").read_bytes())
        self.addCleanup(self.source.close)
        self.pictures = archive.make(self.source, self.root/f"{name}-a.pdf", name)
        copy = pdf.open("pdf", (self.root/f"{name}-a.pdf").read_bytes())
        self.addCleanup(copy.close)
        return copy

    def test_copy_is_complete(self):
        copy = self.archived("everyday")
        self.assertEqual(self.pictures, [])
        text = copy[0].get_text()
        for words in ("Marked words to read é", "Printed in cyan", "Typed box", "Ravi"):
            self.assertIn(words, text)
        self.assertEqual((copy[1].rect.width, copy[1].rect.height), (self.source[1].rect.width, self.source[1].rect.height))
        self.assertEqual([x[:3] for x in copy.get_toc()], [[1, "First & <best>", 1], [2, "दूसरा", 2]])
        self.assertEqual({(x["kind"], x.get("uri") or x.get("page")) for x in copy[0].get_links()}, {(pdf.LINK_URI, "https://example.com/?a=1&b=2"), (pdf.LINK_GOTO, 1)})
        self.assertEqual((copy.metadata["title"], copy.metadata["author"]), ("A <title> & more", "नाम"))
        self.assertIn("<pdfaid:part>2</pdfaid:part>", copy.get_xml_metadata())
        self.assertIn("2025-01-02T03:04:05+05:30", copy.get_xml_metadata())
        self.assertEqual((copy.embfile_count(), copy.is_form_pdf, copy.xref_get_key(copy.pdf_catalog(), "OutputIntents")[0]), (0, False, "array"))
        self.assertTrue(all(kind != "n/a" for page in copy for _, kind, *_ in page.get_fonts()))

    def test_words_from_a_trimmed_font_can_still_be_found(self):
        copy = self.archived("trimmed")
        self.assertEqual((self.pictures, copy[0].get_text().strip()), ([], "Invoice total is due today"))
        self.assertTrue(copy[0].search_for("total is due"))

    def test_page_that_cannot_be_redrawn_becomes_a_picture(self):
        copy = self.archived("drawn_font")
        self.assertEqual((self.pictures, len(copy[0].get_images())), ([0], 1))

    def test_printing_inks_become_screen_colors(self):
        copy = self.archived("ink_gradient")
        self.assertFalse(archive.print_colors(copy))
        self.assertTrue(archive.looks_same(self.source[0], copy[0]))

    def test_type_1_fonts_keep_their_shapes(self):
        old = pdf.Font("tibo")
        new = pdf.Font(fontbuffer=screenfont.modern(old))
        self.assertEqual(new.glyph_count, old.glyph_count)
        look = pdf.mupdf.fz_scale(1000, 1000)
        for letter in "AgQ&8é":
            glyph = old.has_glyph(ord(letter))
            a, b = (pdf.mupdf.fz_bound_path(pdf.mupdf.fz_outline_glyph(f.this, glyph, look), pdf.mupdf.FzStrokeState(), pdf.mupdf.FzMatrix()) for f in (old, new))
            for side in ("x0", "y0", "x1", "y1"):
                self.assertAlmostEqual(getattr(a, side), getattr(b, side), delta=2)
            self.assertAlmostEqual(*(pdf.mupdf.fz_advance_glyph(f.this, glyph, 0) for f in (old, new)), delta=.001)

    def test_lost_parts_are_noticed(self):
        with pdf.open() as one, pdf.open() as two:
            for doc in (one, two):
                doc.new_page().insert_text((60, 100), "Same words", fontsize=12)
            self.assertTrue(archive.looks_same(one[0], two[0]))
            one[0].draw_line((60, 300), (300, 300), width=.7)
            self.assertFalse(archive.looks_same(pdf.open("pdf", one.tobytes())[0], two[0]))
        with pdf.open() as one, pdf.open() as two:
            one.new_page().insert_text((60, 100), "Same words", fontsize=12)
            two.new_page().insert_text((60, 100), "Some words", fontsize=12)
            self.assertFalse(archive.looks_same(one[0], two[0]))

    def test_odd_page_size_is_refused(self):
        with pdf.open() as doc:
            doc.new_page(width=2, height=200)
            with self.assertRaisesRegex(ValueError, "too small"):
                archive.make(doc, self.root/"no.pdf", "no")
        self.assertFalse((self.root/"no.pdf").exists())

    @unittest.skipUnless(VERA.exists() and shutil.which("java"), "veraPDF is not on this computer")
    def test_independent_checker_agrees(self):
        folder = self.root/"copies"
        folder.mkdir()
        for name in SAMPLES:
            self.archived(name)
            shutil.copy(self.root/f"{name}-a.pdf", folder)
        result = subprocess.run(["java", "-jar", str(next(VERA.glob("cli-*.jar"))), "-f", "2b", "--format", "text", str(folder)], capture_output=True, text=True, timeout=60,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        lines = [line for line in result.stdout.splitlines() if line.startswith(("PASS", "FAIL"))]
        self.assertEqual((len(lines), [x for x in lines if not x.startswith("PASS")]), (len(SAMPLES), []))

    def test_window_saves_and_cancels(self):
        self.open("letter.pdf", pages=3)
        target = self.root/"letter - archive.pdf"
        with patch("studio.Sheet.exec", lambda dialog: 1), patch.object(self.w, "destination", lambda name: str(name)), patch.object(QMessageBox, "information") as told:
            self.w.archive_copy()
            self.assertTrue(target.exists())
            self.assertFalse(told.called)
            self.assertIn("Archive copy saved", self.w.status.text())
            target.unlink()
            with patch.object(QProgressDialog, "wasCanceled", lambda dialog: True):
                self.w.archive_copy()
        self.assertEqual([p.name for p in self.root.iterdir()], ["letter.pdf"])
        self.assertFalse(self.w.doc.dirty)
        with patch("studio.Sheet.exec", lambda dialog: 1), patch.object(self.w, "destination", lambda name: str(self.w.path)), patch.object(self.w, "error") as error:
            self.w.archive_copy()
        self.assertTrue(error.called)


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ArchiveTests):
        setattr(ArchiveTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
