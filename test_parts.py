"""Page size, splitting by bookmarks or file size, and bookmarks from headings."""
from pathlib import Path
from unittest.mock import patch
import os
import unittest

import pymupdf as pdf

import bookmark_tools
import links
import objects
import papersize
import parts
from test_easy import EasyTests
from widgets import ExportDialog

A4 = (595.3, 841.9)
LOGO = (Path(__file__).resolve().parent/"assets"/"mh-logo.png").read_bytes()


def book(chapters=4, each=3):
    doc = pdf.open()
    for c in range(chapters):
        for n in range(each):
            page = doc.new_page()
            page.insert_text((60, 40), "The running title", fontsize=16)
            if n == 0:
                page.insert_text((60, 90), f"Chapter {c+1}: Rain", fontsize=22)
            if n == 1:
                page.insert_text((60, 90), f"{c+1}.1 Clouds", fontname="hebo", fontsize=11)
            for i in range(18):
                page.insert_text((60, 130+i*20), f"Plain words of line {i} that tell the story.", fontsize=11)
            page.insert_text((290, 800), str(len(doc)), fontsize=11)
    return doc


class PartsTests(EasyTests):
    # Page size

    def full(self, rotation=0, crop=None):
        """A page with one of everything that has a place."""
        doc = pdf.open()
        page = doc.new_page(width=400, height=500)
        page.insert_text((60, 100), "Target word here", fontsize=14)
        page.insert_text((60, 460), "Outside word", fontsize=14)
        if crop:
            page.set_cropbox(crop)
        page.set_rotation(rotation)
        doc.new_page()
        page = doc[0]
        spot = page.search_for("Target")[0]*page.rotation_matrix
        objects.add(doc, page, {"kind": "Box", "color": [1, 0, 0], "width": 2}, spot+(-3, -3, 3, 3))
        links.add(doc, 0, [spot], "https://example.com")
        page = doc[0]
        page.add_highlight_annot(page.search_for("word")[0].quad)
        field = pdf.Widget()
        field.field_type, field.field_name, field.rect, field.field_value, field.text_fontsize = pdf.PDF_WIDGET_TYPE_TEXT, "f", spot*page.derotation_matrix, "x", 10
        page.add_widget(field)
        doc.set_toc([[1, "Here", 1, 100]])
        return doc

    def test_everything_moves_with_the_page(self):
        for rotation in (0, 90, 180, 270):
            for crop in (None, (40, 60, 330, 400)):
                for grow in (True, False):
                    with self.subTest(rotation, crop=crop, grow=grow), self.full(rotation, crop) as doc:
                        old = doc[0].rect
                        want = objects.bounds(doc, doc[0], objects.annotation_refs(doc, doc[0])[0])
                        spot = doc[0].search_for("Target")[0]*doc[0].rotation_matrix
                        self.assertEqual(papersize.fit(doc, [0], A4, grow=grow), 1)
                        page = doc[0]
                        self.assertEqual(sorted(round(v) for v in page.rect[2:]), [595, 842])
                        self.assertEqual(page.rect.width > page.rect.height, old.width > old.height)
                        zoom = min(page.rect.width/old.width, page.rect.height/old.height) if grow else 1
                        def moved(box):
                            shift = (page.rect.width-old.width*zoom)/2, (page.rect.height-old.height*zoom)/2
                            return pdf.Rect(box)*pdf.Matrix(zoom, 0, 0, zoom, *shift)
                        def same(a, b):
                            for x, y in zip(a, b):
                                self.assertAlmostEqual(x, y, delta=.6)
                        same(page.search_for("Target")[0]*page.rotation_matrix, moved(spot))
                        same(objects.bounds(doc, page, objects.annotation_refs(doc, page)[0]), moved(want))
                        same(page.get_links()[0]["from"], moved(spot))
                        widget = next(page.widgets())
                        same(widget.rect*page.rotation_matrix, moved(spot))
                        self.assertAlmostEqual(widget.text_fontsize, 10*zoom, delta=.1)
                        marked = next(a for a in page.annots() if a.type[0] == pdf.PDF_ANNOT_HIGHLIGHT)
                        self.assertTrue(marked.rect.intersects(page.search_for("word")[0]))
                        # What was cut away stays out of sight.
                        dark = page.get_pixmap(annots=False, colorspace=pdf.csGRAY)
                        inside = moved(old)
                        outside = [dark.pixel(x, y)[0] for x in range(0, dark.width, 3) for y in range(0, dark.height, 3) if not inside.contains((x, y))]
                        self.assertTrue(all(v == 255 for v in outside))
                        self.assertEqual(papersize.fit(doc, [0], A4), 0)

    def test_bookmark_and_pattern_follow(self):
        with self.full() as doc:
            before = doc.get_toc(False)[0][3]["to"].y
            papersize.fit(doc, [0], (800, 1000))
            self.assertAlmostEqual(doc.get_toc(False)[0][3]["to"].y, before*2, delta=2)
        with pdf.open() as doc:
            page = doc.new_page(width=200, height=200)
            page.draw_rect((0, 0, 200, 200), fill=(1, 1, 1))
            pattern = doc.get_new_xref()
            doc.update_object(pattern, "<</PatternType 2/Shading<</ShadingType 2/ColorSpace/DeviceGray/Coords[0 0 200 0]/Function<</FunctionType 2/Domain[0 1]/C0[0]/C1[1]/N 1>>>>>>")
            doc.xref_set_key(page.xref, "Resources", f"<</Pattern<</P1 {pattern} 0 R>>>>")
            doc.update_stream(page.get_contents()[0], b"/Pattern cs /P1 scn 0 0 200 200 re f")
            old = doc[0].get_pixmap()
            papersize.fit(doc, [0], (400, 400))
            new = doc[0].get_pixmap()
            for x in (20, 100, 180):
                self.assertAlmostEqual(old.pixel(x, 100)[0], new.pixel(x*2, 200)[0], delta=4)

    def test_page_size_command(self):
        with pdf.open() as doc:
            doc.new_page(width=300, height=500).insert_text((50, 60), "Small page")
            doc.new_page(width=900, height=600).insert_text((50, 60), "Wide page")
            doc.new_page()
            doc.save(self.root/"mixed.pdf")
        self.w.open_path(self.root/"mixed.pdf")
        with patch("studio.Sheet.exec", lambda dialog: dialog.accept() or True):
            self.w.commands["Page size"].click()
        self.assertEqual([papersize.name(*p.rect[2:]) for p in self.w.doc.pdf], ["A4", "A4 landscape", "A4"])
        self.w.undo.click()
        self.assertEqual(self.w.doc.pdf[0].rect.width, 300)

    def test_added_text_can_be_changed_after_resizing(self):
        with pdf.open() as doc:
            page = doc.new_page(width=300, height=420)
            meta = {"kind": "Text", "text": "Added words", "family": "Helvetica", "size": 12, "bold": False, "italic": False, "color": [0, 0, 0]}
            xref = objects.add(doc, page, meta, (50, 50, 150, 70))
            papersize.fit(doc, [0], (600, 840))
            self.assertAlmostEqual(objects.read(doc, xref)["size"], 24, delta=.1)
            objects.place(doc, doc[0], xref, objects.bounds(doc, doc[0], xref), {"text": "Other words"})
            line = doc[0].get_text("dict")["blocks"][0]["lines"][0]
            self.assertIn("Other words", doc[0].get_text())
            self.assertAlmostEqual(line["spans"][0]["size"], 24, delta=.8)

    # Splitting

    def test_headings_become_bookmarks(self):
        with book() as doc:
            found = parts.headings(doc)
            self.assertEqual([(level, title, page) for level, title, page, _ in found],
                             [x for c in range(4) for x in ((1, f"Chapter {c+1}: Rain", c*3+1), (2, f"{c+1}.1 Clouds", c*3+2))])
        with pdf.open() as doc:
            doc.new_page()
            self.assertEqual(parts.headings(doc), [])

    def test_bookmarks_cut_the_file(self):
        with book() as doc:
            doc.set_toc([[1, "One", 2, 60], [2, "Inner", 3, 60], [1, "Two: a/b?", 5, 500], [1, "Three", 9, 60], [1, "Four", 9, 400]])
            self.assertEqual(parts.by_bookmarks(doc, range(12)), [("Start", [0]), ("One", [1, 2, 3, 4]), ("Two: a/b?", [4, 5, 6, 7]), ("Three", [8]), ("Four", [8, 9, 10, 11])])
            self.assertEqual(parts.by_bookmarks(doc, [5, 6]), [("Two: a/b?", [5, 6])])
        self.assertEqual(parts.file_name('Two: a/b? "x".'), "Two a b x")

    def test_size_groups_are_as_full_as_possible(self):
        weights = [3, 3, 3, 9, 1, 1, 1, 1, 1, 30, 2, 2, 5, 5, 5, 1]
        size = lambda some: sum(weights[p] for p in some)
        groups = parts.by_size(list(range(16)), 10, size)
        self.assertEqual([p for g in groups for p in g], list(range(16)))
        for one, following in zip(groups, groups[1:]):
            self.assertTrue(size(one) <= 10 or len(one) == 1)
            self.assertGreater(size(one)+weights[following[0]], 10)

    def split(self, choose):
        folder = self.root/"out"
        folder.mkdir()
        def run(dialog):
            choose(dialog)
            self.assertTrue(dialog.ok.isEnabled())
            return True
        with patch.object(ExportDialog, "exec", run), patch("main.QFileDialog.getExistingDirectory", return_value=str(folder)), patch.object(self.w, "show_export_result"):
            self.w.commands["Split"].click()
        return sorted(folder.glob("*/*"))

    def test_split_by_headings_in_the_app(self):
        book().save(self.root/"book.pdf")
        self.w.open_path(self.root/"book.pdf")
        dialog = ExportDialog(self.w, True)
        dialog.way.setCurrentIndex(1)
        self.assertFalse(dialog.ok.isEnabled())
        dialog.deleteLater()
        dialog = bookmark_tools.BookmarkDialog(self.w)
        dialog.find()
        self.assertEqual(len(dialog.toc), 8)
        dialog.deleteLater()
        files = self.split(lambda d: d.way.setCurrentIndex(1))
        self.assertEqual([f.name for f in files], [f"{n:02d} - Chapter {n} Rain.pdf" for n in range(1, 5)])
        for n, file in enumerate(files):
            with pdf.open(file) as part:
                self.assertEqual(len(part), 3)
                self.assertIn(f"Chapter {n+1}", part[0].get_text())

    def test_split_by_file_size_in_the_app(self):
        with pdf.open() as doc:
            for n in range(9):
                noise = pdf.Pixmap(pdf.csRGB, 200, 200, os.urandom(120000), False)
                doc.new_page().insert_image((50, 50, 400, 400), pixmap=noise)
            doc.save(self.root/"heavy.pdf")
        self.w.open_path(self.root/"heavy.pdf")
        def choose(dialog):
            dialog.way.setCurrentIndex(2)
            dialog.limit.setValue(.5)
        files = self.split(choose)
        self.assertEqual([f.name for f in files], [f"heavy - part {n:02d}.pdf" for n in (1, 2, 3)])
        self.assertTrue(all(f.stat().st_size <= 500000 for f in files))
        self.assertEqual([len(pdf.open(f)) for f in files], [4, 4, 1])


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(PartsTests):
        setattr(PartsTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
