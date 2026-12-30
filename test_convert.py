"""Conversions in both directions, including failures. Office tests need Office."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import unittest
import xml.etree.ElementTree as ET

import pymupdf as pdf

import convert
from main import application


def report():
    doc = pdf.open()
    page = doc.new_page()
    page.insert_text((60, 80), "Quarterly report", fontname="hebo", fontsize=24, color=(.8, .1, .1))
    page.insert_textbox((60, 110, 500, 180), "This paragraph is long enough to wrap onto a second line, so the export has to join both lines into a single paragraph again.", fontsize=12)
    for x in (60, 220, 380):
        page.draw_line((x, 200), (x, 280))
    for y in (200, 240, 280):
        page.draw_line((60, y), (380, y))
    for r, row in enumerate([["Name", "Code"], ["Asha", "00123"]]):
        for c, text in enumerate(row):
            page.insert_text((68+c*160, 225+r*40), text, fontsize=11)
    pix = pdf.Pixmap(pdf.csRGB, pdf.IRect(0, 0, 80, 60))
    pix.set_rect(pix.irect, (20, 90, 200))
    page.insert_image((60, 320, 220, 440), pixmap=pix)
    doc.new_page(width=842, height=595).insert_text((60, 90), "Landscape page ₹".replace("₹", "Rs"), fontsize=14)
    return doc


class ConvertTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        self.folder = TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def make(self, name, content):
        path = self.root/name
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return convert.to_pdf(path, self.root)

    def test_text_keeps_unicode_and_flows_over_pages(self):
        with self.make("a.txt", "Total ₹ 250\nनमस्ते\n"+"\n".join(f"Row {i}" for i in range(200))) as doc:
            self.assertGreater(len(doc), 2)
            self.assertIn("₹ 250", doc[0].get_text().replace("\xa0", " "))
            self.assertIn("Row 199", doc[-1].get_text().replace("\xa0", " "))
        with self.make("b.txt", "Größe".encode("utf-16")) as doc:
            self.assertIn("Größe", doc[0].get_text())
        with self.assertRaises(ValueError):
            self.make("empty.txt", "  \n")

    def test_csv_keeps_codes_as_written(self):
        with self.make("a.csv", "Name;Code\nAsha;00123\n\"Rao; R\";<b>7</b>\n") as doc:
            text = doc[0].get_text().replace("\xa0", " ")
            for value in ("00123", "Rao; R", "<b>7</b>"):
                self.assertIn(value, text)
            self.assertTrue(doc[0].get_drawings())

    def test_markdown_structure(self):
        with self.make("a.md", "# Title\n\nSome **bold** text\nand more.\n\n- item one\n- item two\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n```\ncode here\n```\n") as doc:
            text = doc[0].get_text().replace("\xa0", " ")
            for value in ("Title", "bold", "item one", "item two", "code here"):
                self.assertIn(value, text)
            self.assertNotIn("**", text)
            sizes = {s["text"].strip(): s["size"] for b in doc[0].get_text("dict")["blocks"] for line in b.get("lines", []) for s in line["spans"]}
            self.assertGreater(sizes["Title"], 18)

    def test_svg_and_unsupported(self):
        with self.make("a.svg", '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100"><rect width="90" height="50" fill="red"/></svg>') as doc:
            self.assertEqual(len(doc), 1)
        with self.assertRaisesRegex(ValueError, "can’t be converted"):
            self.make("a.mp3", b"x")
        with self.assertRaises(ValueError):
            convert.to_pdf(self.root/"missing.docx", self.root)

    @unittest.skipUnless(convert.edge_path(), "Edge is not installed")
    def test_web_pdf_waits_for_complete_output(self):
        from unittest.mock import patch
        target = self.root/"delayed.pdf"
        with report() as doc:
            data = doc.tobytes()
        target.write_bytes(data[:32])
        def finish(_):
            target.write_bytes(data)
        with patch.object(convert,"run",return_value=(0,"")), patch.object(convert.time,"sleep",finish):
            self.assertTrue(convert.web_pdf(self.root/"page.html",target,self.root,None))
        self.assertEqual(target.read_bytes(),data)

    def test_web_page_without_scripts(self):
        with self.make("a.html", "<h1>Invoice</h1><p id=x>Static</p><script>document.getElementById('x').textContent='Changed'</script>") as doc:
            self.assertIn("Static", doc[0].get_text())
        pix = pdf.Pixmap(pdf.csRGB, pdf.IRect(0, 0, 30, 30))
        pix.set_rect(pix.irect, (200, 20, 20))
        pix.save(str(self.root/"logo.png"))
        (self.root/"look.css").write_text("p {font-size:40px}")
        page = "<!DOCTYPE html><html><head><meta charset=utf-8><link rel=stylesheet href=look.css></head><body><p>₹ 500</p><img src=logo.png></body></html>"
        with self.make("b.html", page) as doc:
            self.assertIn("₹ 500", doc[0].get_text().replace("\xa0", " "))
            self.assertTrue(doc[0].get_images())
            self.assertGreater(doc[0].get_text("dict")["blocks"][0]["lines"][0]["spans"][0]["size"], 25)

    def test_word_export_keeps_style_table_picture_and_page_size(self):
        with report() as doc:
            self.assertTrue(convert.export_word(doc, [0, 1], self.root/"r.docx"))
        with ZipFile(self.root/"r.docx") as word:
            xml = word.read("word/document.xml").decode()
            self.assertEqual(len([n for n in word.namelist() if "media" in n]), 1)
        ET.fromstring(xml)
        self.assertIn('<w:b/><w:color w:val="CC1A1A"/><w:sz w:val="48"/>', xml)
        self.assertIn("00123", xml)
        self.assertEqual(xml.count("<w:tbl>"), 1)
        self.assertEqual(xml.count("<w:gridCol "), 2)
        self.assertEqual(xml.count('w:orient="landscape"'), 1)
        paragraphs = ["".join(ET.fromstring(xml).itertext())]
        self.assertIn("so the export has to join both lines into a single paragraph again.", paragraphs[0])

    @unittest.skipUnless(convert.office_ready("word-pdf"), "Word is not installed")
    def test_word_round_trip_opens_in_real_word(self):
        with report() as doc:
            convert.export_word(doc, [0, 1], self.root/"r.docx")
        with convert.to_pdf(self.root/"r.docx", self.root) as back:
            self.assertEqual(len(back), 2)
            text = " ".join(back[0].get_text().split())
            for value in ("Quarterly report", "00123", "single paragraph again."):
                self.assertIn(value, text)
            self.assertTrue(back[0].get_images())
            self.assertGreater(back[1].rect.width, back[1].rect.height)

    @unittest.skipUnless(convert.office_ready("excel-pdf"), "Excel is not installed")
    def test_excel_to_pdf(self):
        from table_export import export_tables
        with report() as doc:
            export_tables(doc, [0], self.root/"t.xlsx")
        with convert.to_pdf(self.root/"t.xlsx", self.root) as back:
            self.assertIn("00123", back[0].get_text())

    @unittest.skipUnless(convert.office_ready("powerpoint-pdf"), "PowerPoint is not installed")
    def test_slides_there_and_back(self):
        with report() as doc:
            convert.export_slides(doc, [0, 1], self.root/"s.pptx", self.root)
        with convert.to_pdf(self.root/"s.pptx", self.root) as back:
            self.assertEqual(len(back), 2)
            self.assertTrue(back[0].get_images())

    @unittest.skipUnless(convert.office_ready("word-pdf"), "Word is not installed")
    def test_damaged_word_file_reports_an_error(self):
        with self.assertRaisesRegex(ValueError, "could not convert"):
            self.make("bad.docx", b"PK\x03\x04 not a document")

    def test_word_export_includes_form_values_and_band_color(self):
        with pdf.open() as doc:
            page = doc.new_page()
            page.draw_rect((0, 0, 595, 80), fill=(.07, .13, .26), color=None)
            page.insert_text((60, 50), "White title", fontsize=20, color=(1, 1, 1))
            field = pdf.Widget()
            field.field_name, field.field_type = "who", pdf.PDF_WIDGET_TYPE_TEXT
            field.rect, field.field_value = pdf.Rect(60, 120, 300, 145), "Asha Rao"
            page.add_widget(field)
            convert.export_word(doc, [0], self.root/"f.docx")
            self.assertTrue(list(doc[0].widgets()), "The open document must not change")
        xml = ZipFile(self.root/"f.docx").read("word/document.xml").decode()
        self.assertIn("Asha Rao", xml)
        self.assertIn('w:fill="122142"', xml)
        self.assertIn('w:color w:val="FFFFFF"', xml)

    def test_window_opens_and_combines_other_files(self):
        from main import Window
        window = Window()
        window.error = lambda e: self.fail(str(e))
        (self.root/"notes.md").write_text("# Plan", encoding="utf-8")
        (self.root/"codes.csv").write_text("A,B\n1,002", encoding="utf-8")
        self.assertTrue(window.open_path(self.root/"notes.md"))
        self.assertEqual(window.path.name, "notes.pdf")
        self.assertTrue(window.doc.dirty)
        self.assertFalse(window.path.is_absolute())
        window.combine([self.root/"codes.csv"])
        self.assertEqual(len(window.doc.pdf), 2)
        self.assertIn("002", window.doc.pdf[1].get_text())
        for session in window.sessions:
            session.doc.saved = session.doc.rev
        window.close()

    def test_cancel_stops_a_running_converter(self):
        with self.assertRaises(convert.Cancelled):
            convert.run(["powershell", "-NoProfile", "-Command", "Start-Sleep 30"], lambda: False)

    def test_html_markdown_and_picture_exports(self):
        with report() as doc:
            convert.export_html(doc, [0], self.root/"r.html", "A <title>")
            convert.export_markdown(doc, [0], self.root/"r.md")
            self.assertEqual(convert.export_pictures(doc, [0], self.root), 1)
            with self.assertRaises(ValueError):
                convert.export_pictures(doc, [1], self.root)
        self.assertIn("A &lt;title&gt;", (self.root/"r.html").read_text(encoding="utf-8"))
        self.assertTrue((self.root/"r.md").read_text(encoding="utf-8").startswith("# Quarterly report"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
