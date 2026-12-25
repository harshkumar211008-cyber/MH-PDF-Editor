"""Generated fixtures only. Exercise persistence through the real window and an independent reader."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time
import unittest
from unittest.mock import patch

import pymupdf as pdf
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

import canvas
import joined
from document import Document, open_pdf, write_copy
from main import Window, application

# Project-local QA tools, never imported into the packaged application.
sys.path.append(str(Path(__file__).resolve().parent.parent / "analysis" / "tools"))
import pypdfium2 as pdfium
import psutil


def fingerprint(doc):
    pages = []
    for page in doc:
        spans = [(s["text"], s["font"], s["size"], s["origin"], s["bbox"])
                 for b in page.get_text("dict")["blocks"] if b["type"] == 0
                 for line in b["lines"] for s in line["spans"]]
        notes = [(a.type[0], tuple(a.rect), a.info["content"]) for a in page.annots()]
        pages.append((tuple(page.rect), page.rotation, spans, notes, page.get_pixmap(dpi=96).digest))
    return pages


class RoundTripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def window(self):
        w = Window()
        w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        w.error = lambda exc: self.fail(str(exc))
        w.show()
        def close():
            for session in w.sessions:
                session.doc.saved = session.doc.rev
            w.close()
        self.addCleanup(close)
        return w

    def test_mixed_save_as_reopen_and_independent_reader(self):
        original = self.root/"fixture.pdf"
        with pdf.open() as doc:
            doc.new_page(width=400,height=500).insert_text((32,52), "Before", fontname="hebo", fontsize=17)
            second = doc.new_page(width=600,height=320)
            joined.insert(second, pdf.Rect(40,50,520,130), "नमस्ते दुनिया", "नमस्ते दुनिया",
                          css="body{font-size:18px}")
            second.set_rotation(90)
            with pdf.open() as art:
                art.new_page(width=240,height=120).insert_text((20,55), "Scan only")
                scan = doc.new_page(width=240,height=120)
                scan.insert_image(scan.rect, pixmap=art[0].get_pixmap())
            doc.save(original)
        source = original.read_bytes()
        w = self.window()
        self.assertTrue(w.open_path(original))
        def edit():
            p = w.doc.page
            p.insert_text((38,135), "After", fontname="cour", fontsize=14)
            p.add_text_annot((240,150), "QA note")
            p.add_highlight_annot(p.search_for("After"))
        self.assertTrue(w.change(edit))
        expected = fingerprint(w.doc.pdf)
        self.assertEqual(len(expected[0][3]), 2)
        self.assertEqual(expected[0][2][-1][:4], ("After", "Courier", 14.0, (38.0,135.0)))
        target = self.root/"reviewed copy.pdf"
        with patch.object(w,"destination",return_value=str(target)):
            self.assertTrue(w.save_as())
        self.assertEqual(original.read_bytes(),source)
        with open_pdf(target) as saved:
            self.assertFalse(saved.is_repaired)
            self.assertEqual(len(saved),3)
            self.assertEqual(fingerprint(saved),expected)
            self.assertIn("नमस्ते", joined.clean(saved[1].get_text()))
            self.assertFalse(saved[2].get_text().strip())
        with pdfium.PdfDocument(str(target)) as reader:
            self.assertEqual(len(reader),3)
            self.assertIn("After",reader[0].get_textpage().get_text_bounded())
            for n, size in enumerate(((400,500),(320,600),(240,120))):
                page = reader[n]
                self.assertEqual(page.get_size(),size)
                bitmap = page.render(scale=1)
                self.assertEqual((bitmap.width,bitmap.height),size)
                self.assertGreater(len(set(bytes(bitmap.buffer))),1)

    def test_long_history_with_split_reorder_and_merge(self):
        doc = pdf.open()
        for i in range(3):
            doc.new_page(width=300,height=400).insert_text((20,30),f"Page {i+1}")
        model = Document(doc)
        self.addCleanup(lambda: model.pdf.close())
        first = fingerprint(model.pdf)
        for i in range(12):
            model.change(lambda: model.page.insert_text((35,60+15*i),f"Round {i}"))
            model.change(lambda: model.page.add_text_annot((170,65+15*i),f"Note {i}"))
            model.change(lambda: model.page.set_rotation((model.page.rotation+90)%360))
            model.change(lambda: model.move(1 if model.index == 0 else -1))
        model.change(model.insert_blank)
        model.change(lambda: model.pdf.delete_page(model.index))
        self.assertEqual(len(model.past),50)
        last = fingerprint(model.pdf)
        self.assertNotEqual(first,last)
        for _ in range(50):
            model.travel()
        self.assertEqual(fingerprint(model.pdf),first)
        for _ in range(50):
            model.travel(True)
        self.assertEqual(fingerprint(model.pdf),last)
        model.extract([2,0],self.root/"part.pdf")
        model.extract([1],self.root/"tail.pdf")
        with open_pdf(self.root/"part.pdf") as part, open_pdf(self.root/"tail.pdf") as tail:
            part.insert_pdf(tail)
            write_copy(part,self.root/"combined.pdf")
        with open_pdf(self.root/"combined.pdf") as saved:
            self.assertEqual(fingerprint(saved),[last[2],last[0],last[1]])

    def test_untrusted_links_do_not_launch_automatically(self):
        w = self.window()
        w.blank()
        with patch("PySide6.QtGui.QDesktopServices.openUrl") as launch, \
                patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.No) as ask:
            for uri in ("javascript:void(0)", "file:///example.pdf", "data:text/plain,test"):
                w.open_link({"kind":pdf.LINK_URI, "uri":uri})
            w.open_link({"kind":pdf.LINK_LAUNCH, "file":"example.pdf"})
            ask.assert_not_called()
            w.open_link({"kind":pdf.LINK_URI, "uri":"https://example.org/"})
            ask.assert_called_once()
            launch.assert_not_called()

    def test_invalid_input_and_cancel_keep_live_edit(self):
        w = self.window()
        w.blank()
        self.assertTrue(w.change(lambda: w.doc.page.insert_text((30,60),"Keep draft")))
        before = fingerprint(w.doc.pdf)
        for name, data in (("empty",b""),("corrupt",b"%PDF-1.7\nnot a document\n%%EOF")):
            bad = self.root/(name+".pdf")
            bad.write_bytes(data)
            with patch.object(w,"error") as message:
                self.assertFalse(w.open_path(bad))
                message.assert_called_once()
            self.assertEqual(bad.read_bytes(),data)
        with patch.object(w,"destination",return_value=""):
            self.assertFalse(w.save_as())
        self.assertEqual(fingerprint(w.doc.pdf),before)
        self.assertTrue(w.doc.dirty)

    def test_large_document_search_zoom_scroll_and_save(self):
        path = self.root/"many.pdf"
        with pdf.open() as doc:
            for i in range(128):
                p = doc.new_page(width=450+i%3*40,height=600)
                p.insert_text((30,70), f"Sheet {i+1:03d}")
                if i==127:
                    p.insert_text((30,125),"FinalMarker")
            doc.save(path)
        w = self.window()
        proc = psutil.Process()
        initial = proc.memory_info().rss
        start = time.perf_counter()
        self.assertTrue(w.open_path(path))
        elapsed = time.perf_counter()-start
        samples = [proc.memory_info().rss]
        for n in (0,31,64,127):
            w.go(n)
            w.zoom(1.25,reset=True)
            QTest.qWait(30)
            self.assertFalse(canvas.render(w.doc.pdf[n],1.25).isNull())
            samples.append(proc.memory_info().rss)
        w.go(0)
        w.show_find()
        w.find.query.setText("FinalMarker")
        search = time.perf_counter()
        while w.find.timer.isActive() or w.find.debounce.isActive():
            self.assertLess(time.perf_counter()-search,30)
            QTest.qWait(15)
            samples.append(proc.memory_info().rss)
        duration = time.perf_counter()-search
        self.assertEqual([item[0] for item in w.find.hits],[127])
        self.assertEqual(w.doc.index,127)
        w.find.dismiss()
        w.rotate()
        target = self.root/"many-edited.pdf"
        save = time.perf_counter()
        with patch.object(w,"destination",return_value=str(target)):
            self.assertTrue(w.save_as())
        write_time = time.perf_counter()-save
        samples.append(proc.memory_info().rss)
        with open_pdf(target) as saved:
            self.assertEqual((len(saved),saved[127].rotation),(128,90))
        print(f"QA128 open={elapsed:.3f}s search={duration:.3f}s save={write_time:.3f}s "
              f"initial_RSS={initial/2**20:.1f}MiB sampled_max_RSS={max(samples)/2**20:.1f}MiB",flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
