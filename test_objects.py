"""Movable marks, font matching, history size, backups and crash recovery."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest

import pymupdf as pdf

import fonts
import objects
from appdata import AppData, Recovery, find_home
from document import Document, segments, write_text, undo_size

RED = (.9, .1, .1)


def text_meta(text="Hello", **extra):
    return {"kind": "Text", "text": text, "family": "Helvetica", "size": 14, "bold": False,
            "italic": False, "color": [0, 0, 0], **extra}


def ink(page, box):
    pix = page.get_pixmap(clip=pdf.Rect(box) , dpi=72, colorspace=pdf.csRGB)
    return sum(1 for i in range(0, len(pix.samples), 3) if min(pix.samples[i:i+3]) < 200)


class ObjectTests(unittest.TestCase):
    def test_marks_survive_saving_and_move_on_rotated_and_cropped_pages(self):
        for angle in (0, 90, 180, 270):
            doc = pdf.open()
            page = doc.new_page()
            page.set_cropbox(pdf.Rect(40, 30, 560, 800))
            page.set_rotation(angle)
            box = pdf.Rect(100, 200, 220, 260)
            meta, _ = objects.shape("Whiteout", [(0, 0), (1, 1)], RED, 2)
            xref = objects.add(doc, page, {**meta, "kind": "Box"}, box)
            self.assertGreater(ink(doc[0], box), 100)
            doc = pdf.open("pdf", doc.tobytes(garbage=3, deflate=True))
            page = doc[0]
            (xref, found, meta, kind), = objects.listing(doc, page)
            self.assertEqual(kind, "Box")
            for a, b in zip(found, box):
                self.assertAlmostEqual(a, b, delta=.01)
            moved = pdf.Rect(150, 330, 330, 400)
            objects.place(doc, page, xref, moved)
            self.assertEqual(ink(doc[0], box), 0)
            self.assertGreater(ink(doc[0], moved), 100)
            for a, b in zip(objects.bounds(doc, doc[0], xref), moved):
                self.assertAlmostEqual(a, b, delta=.01)

    def test_text_reads_upright_when_flattened_on_every_rotation(self):
        for angle in (0, 90, 180, 270):
            doc = pdf.open()
            page = doc.new_page()
            page.set_rotation(angle)
            meta = text_meta("Paid ₹ 250 नमस्ते")
            width, height = objects.measure(meta)
            objects.add(doc, page, meta, (80, 120, 80+width, 120+height))
            self.assertIn("Paid", doc[0].get_text())
            self.assertEqual(list(segments(doc[0])), [])
            with pdf.open("pdf", doc.tobytes()) as copy:
                objects.flatten(copy)
                self.assertEqual(objects.listing(copy, copy[0]), [])
                self.assertTrue(list(segments(copy[0])))
                self.assertIn("₹ 250", copy[0].get_text())
                line = copy[0].get_text("dict")["blocks"][0]["lines"][0]
                turned = pdf.Point(line["dir"])*copy[0].rotation_matrix - pdf.Point(0, 0)*copy[0].rotation_matrix
                self.assertAlmostEqual(turned.x, 1, delta=.01)
                shown = pdf.Rect(line["bbox"])*copy[0].rotation_matrix
                self.assertAlmostEqual(shown.x0, 80, delta=2)
                self.assertAlmostEqual(shown.y0, 120, delta=8)
            self.assertEqual(len(objects.listing(doc, doc[0])), 1)

    def test_text_wraps_when_narrowed_and_restyles(self):
        doc = pdf.open()
        meta = text_meta("A sentence that is long enough to wrap")
        width, height = objects.measure(meta)
        xref = objects.add(doc, doc.new_page(), meta, (50, 50, 50+width, 50+height))
        objects.place(doc, doc[0], xref, (50, 50, 140, 50+height))
        self.assertGreater(objects.bounds(doc, doc[0], xref).height, height*2)
        objects.place(doc, doc[0], xref, objects.bounds(doc, doc[0], xref), {"text": "Short", "size": 30})
        meta = objects.read(doc, xref)
        self.assertEqual((meta["text"], meta["size"]), ("Short", 30))
        self.assertAlmostEqual(objects.bounds(doc, doc[0], xref).width, 90, delta=.1)

    def test_flatten_keeps_comments_links_and_fields(self):
        from operations import create_field
        doc = pdf.open()
        page = doc.new_page()
        page.add_text_annot((300, 300), "Keep")
        page.insert_link({"kind": pdf.LINK_URI, "from": pdf.Rect(10, 10, 60, 30), "uri": "https://example.com"})
        create_field(page, pdf.Rect(50, 400, 200, 430), "Text field", "Name")
        doc.new_page().add_text_annot((100, 100), "Other page")
        meta = text_meta("Fixed")
        objects.add(doc, doc[0], meta, (80, 80, 180, 100))
        before = doc[0].get_pixmap().samples
        self.assertTrue(objects.flatten(doc))
        self.assertIn("Fixed", doc[0].get_text())
        self.assertEqual(before, doc[0].get_pixmap().samples)
        self.assertEqual([a.type[1] for a in doc[0].annots(types=[pdf.PDF_ANNOT_TEXT])], ["Text"])
        self.assertEqual(len(doc[0].get_links()), 1)
        self.assertEqual(len(list(doc[0].widgets())), 1)
        self.assertEqual(len(list(doc[1].annots())), 1)
        self.assertFalse(objects.flatten(doc))

    def test_duplicate_remove_and_undo(self):
        doc = pdf.open()
        doc.new_page()
        model = Document(doc)
        made = []
        model.change(lambda: made.append(objects.add(model.pdf, model.page, text_meta(), (50, 50, 150, 70))))
        model.change(lambda: objects.copy_to(model.pdf, model.page, made[0], model.page, (50, 90, 150, 110)))
        self.assertEqual(len(objects.listing(model.pdf, model.page)), 2)
        model.change(lambda: objects.remove(model.pdf, model.page, made[0]))
        (_, box, _, _), = objects.listing(model.pdf, model.page)
        self.assertAlmostEqual(box.y0, 90, delta=.01)
        model.travel()
        self.assertEqual(len(objects.listing(model.pdf, model.page)), 2)
        model.travel(); model.travel()
        self.assertEqual(objects.listing(model.pdf, model.page), [])
        self.assertFalse(model.dirty)

    def test_every_shape_draws_inside_its_box(self):
        for mode in objects.SHAPES:
            doc = pdf.open()
            page = doc.new_page()
            if mode == "Whiteout":
                page.draw_rect((0, 0, 595, 842), fill=(0, 0, 0))
            meta, box = objects.shape(mode, [(100, 100), (140, 150), (200, 160)], RED, 3)
            objects.add(doc, page, meta, box)
            if mode == "Whiteout":
                self.assertEqual(doc[0].get_pixmap().pixel(150, 130), (255, 255, 255))
            else:
                self.assertGreater(ink(doc[0], box), 60, mode)
                outside = pdf.Rect(box.x1+2, box.y0, box.x1+60, box.y1)
                self.assertEqual(ink(doc[0], outside), 0, mode)

    def test_straight_lines_have_a_usable_box(self):
        doc = pdf.open()
        meta, box = objects.shape("Line", [(100, 100), (200, 100)], RED, 2)
        objects.add(doc, doc.new_page(), meta, box)
        self.assertGreater(ink(doc[0], box), 60)

    def test_word_highlight_is_a_standard_annotation(self):
        for angle in (0, 90, 180, 270):
            doc = pdf.open()
            page = doc.new_page()
            page.insert_text((100, 200), "Invoice total", fontsize=20)
            page.set_rotation(angle)
            words = [pdf.Rect(w[:4])*page.rotation_matrix for w in page.get_text("words")]
            objects.mark_text(page, "Highlight", [w.normalize() for w in words], (1, .87, .07))
            annotation, = doc[0].annots()
            self.assertEqual(annotation.type[1], "Highlight")
            target = pdf.Rect(words[0]).normalize()
            pix = doc[0].get_pixmap(clip=target)
            yellow = sum(1 for i in range(0, len(pix.samples), 3)
                         if pix.samples[i] > 200 and pix.samples[i+2] < 120)
            self.assertGreater(yellow, pix.width*pix.height*.4, angle)


class DocumentTests(unittest.TestCase):
    def test_history_shares_unchanged_content(self):
        doc = pdf.open()
        page = doc.new_page()
        page.insert_image((0, 0, 500, 500), pixmap=pdf.Pixmap(pdf.csRGB, 900, 900, os.urandom(2430000), False))
        model = Document(doc)
        for n in range(20):
            model.change(lambda: model.page.draw_line((1, n), (50, n)))
        whole = len(model.past[-1].data)
        self.assertLess(undo_size(model.past), whole*2.2)
        for _ in range(20):
            model.travel()
        self.assertEqual(model.page.get_drawings(), [])
        for _ in range(20):
            model.travel(True)
        self.assertEqual(len(model.page.get_drawings()), 20)

    @unittest.skipUnless(Path(r"C:\Windows\Fonts\georgia.ttf").exists(), "Georgia is not installed")
    def test_edit_keeps_the_original_font(self):
        doc = pdf.open()
        page = doc.new_page()
        page.insert_text((50, 80), "Invoice total 500", fontname="F0", fontfile=r"C:\Windows\Fonts\georgia.ttf", fontsize=16)
        doc.subset_fonts()
        doc = pdf.open("pdf", doc.tobytes())
        page = doc[0]
        span = next(segments(page))
        text = "Quarterly total 987"
        data = fonts.matching(doc, page, span["font"], text)
        self.assertIsNotNone(data)
        write_text(page, None, span, text, 16, "Helvetica", False, False, (0, 0, 0), fontdata=data)
        after, = segments(page)
        self.assertEqual(after["text"], text)
        self.assertIn("Georgia", after["font"])

    def test_unknown_font_falls_back(self):
        doc = pdf.open()
        self.assertIsNone(fonts.matching(doc, doc.new_page(), "ABCDEF+NoSuchFont-Bold", "x"))


class DataTests(unittest.TestCase):
    def test_data_stays_in_the_product_folder(self):
        with TemporaryDirectory() as root:
            deep = Path(root)/"MH PDF Editor"/"Versions"/"4.0"
            deep.mkdir(parents=True)
            self.assertEqual(find_home(deep).name, "MH PDF Editor")
            self.assertEqual(find_home("C:/Windows/System32"), Path("C:/Windows/System32").resolve())

    def test_backups_keep_original_and_limit_count(self):
        import appdata
        with TemporaryDirectory() as root:
            data = AppData(Path(root)/"Data")
            file = Path(root)/"bill.pdf"
            file.write_bytes(b"original")
            unrelated = data.root/"Backups"/"my own file.pdf"
            unrelated.write_bytes(b"mine")
            first = data.backup(file)
            self.assertEqual(first.read_bytes(), b"original")
            for _ in range(appdata.BACKUP_LIMIT+3):
                last = data.backup(file)
            self.assertTrue(last.exists())
            self.assertTrue(unrelated.exists())
            self.assertEqual(len(list((data.root/"Backups").iterdir())), appdata.BACKUP_LIMIT+1)

    def test_crash_recovery_isolates_same_named_drafts_and_incomplete_writes(self):
        with TemporaryDirectory() as root:
            data = AppData(root)
            session = Recovery(data)
            with pdf.open() as doc:
                doc.new_page().insert_text((40, 50), "First draft")
                session.write("first", doc.tobytes(), {"name": "Invoice.pdf", "time": "1"})
                doc.new_page().insert_text((40, 50), "Second draft")
                session.write("second", doc.tobytes(), {"name": "Invoice.pdf", "time": "2"})
            # Simulate a third tab interrupted before its sidecar was complete.
            try:
                (session.folder/"third.json").write_bytes(b'{"name":')
                (session.folder/"third.pdf").write_bytes(b"%PDF")
                (session.folder/"second.pdf.tmp").write_bytes(b"unfinished")
            finally:
                session.finish()
            reader = Recovery(data)
            newer, older = reader.abandoned()
            self.assertEqual([newer["name"], older["name"]], ["Invoice.pdf"]*2)
            with pdf.open(newer["file"]) as recovered:
                self.assertEqual(len(recovered), 2)
                self.assertIn("Second draft", recovered[1].get_text())
            Recovery.forget(newer)
            remaining, = reader.abandoned()
            self.assertEqual(remaining, older)
            with pdf.open(remaining["file"]) as recovered:
                self.assertEqual(len(recovered), 1)
                self.assertIn("First draft", recovered[0].get_text())

    def test_recovery_ignores_live_windows_and_finds_crashed_ones(self):
        with TemporaryDirectory() as root:
            data = AppData(root)
            running = Recovery(data)
            running.write("a", b"%PDF", {"name": "bill.pdf", "time": "1"})
            self.assertEqual(Recovery(data).abandoned(), [])
            running.lock.unlock()
            item, = Recovery(data).abandoned()
            self.assertEqual((item["name"], item["file"].read_bytes()), ("bill.pdf", b"%PDF"))
            Recovery.forget(item)
            self.assertEqual(Recovery(data).abandoned(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
