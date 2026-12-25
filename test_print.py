"""The print page: page choice, layouts, and the printed result itself."""
from unittest.mock import patch
import unittest

import pymupdf as pdf
from PySide6.QtCore import QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QScrollArea

import printing
from test_easy import EasyTests

STYLE = dict(per_sheet=1, booklet=False, orientation="auto", scale="fit", percent=100, margin=0, border=False, gray=False, marks=True)
A4 = 595, 842


class LayoutTests(unittest.TestCase):
    def test_pages(self):
        pick = printing.pick_pages
        self.assertEqual(pick(5, 2, "all"), [0, 1, 2, 3, 4])
        self.assertEqual(pick(5, 2, "current"), [2])
        self.assertEqual(pick(9, 0, "custom", "1, 3-6", "even"), [3, 5])
        self.assertEqual(pick(5, 0, "all", part="odd", backwards=True), [4, 2, 0])
        with self.assertRaises(ValueError):
            pick(5, 0, "custom", "9")

    def test_booklet_reads_in_order_when_folded(self):
        self.assertEqual(printing.booklet([0, 1, 2, 3]), [(3, 0), (1, 2)])
        self.assertEqual(printing.booklet(range(5)), [(None, 0), (1, None), (None, 2), (3, 4)])
        for count in (1, 4, 7, 12):
            sides = printing.booklet(range(count))
            self.assertEqual(sorted(p for side in sides for p in side if p is not None), list(range(count)))
            self.assertEqual(len(sides) % 2, 0)

    def test_every_page_stays_inside_the_paper(self):
        sizes = [(595, 842), (842, 595), (300, 1200), (2000, 500)]
        for per in printing.GRID:
            for way in ("auto", "portrait", "landscape"):
                for book in (False, True):
                    land, sheets = printing.layout(sizes, [0, 1, 2, 3], A4, (12, 12, 12, 12), {**STYLE, "per_sheet": per, "orientation": way, "booklet": book, "margin": 20})
                    paper = QRectF(19, 19, (842 if land else 595)-38, (595 if land else 842)-38)
                    boxes = [entry for sheet in sheets for entry in sheet]
                    self.assertEqual(sorted(b[0] for b in boxes), [0, 1, 2, 3])
                    for _, cell, box, _ in boxes:
                        self.assertTrue(paper.contains(box), (per, way, book, box))
                        self.assertTrue(cell.adjusted(-.1, -.1, .1, .1).contains(box))

    def test_direction_and_scale(self):
        self.assertFalse(printing.layout([A4], [0], A4, (0,)*4, STYLE)[0])
        self.assertTrue(printing.layout([(842, 595)], [0], A4, (0,)*4, STYLE)[0])
        self.assertTrue(printing.layout([A4]*2, [0, 1], A4, (0,)*4, {**STYLE, "per_sheet": 2})[0])
        for mode, expected in (("actual", 200), ("shrink", 200), ("fit", 595)):
            box = printing.layout([(200, 200)], [0], A4, (0,)*4, {**STYLE, "scale": mode})[1][0][0][2]
            self.assertAlmostEqual(box.width(), expected, delta=.1)
        box = printing.layout([(200, 200)], [0], A4, (0,)*4, {**STYLE, "scale": "custom", "percent": 150})[1][0][0][2]
        self.assertAlmostEqual(box.width(), 300, delta=.1)


class WindowTests(EasyTests):
    def colors(self, count=4):
        path = self.root/"colors.pdf"
        with pdf.open() as doc:
            for n in range(count):
                page = doc.new_page()
                page.draw_rect((100, 100, 300, 300), fill=[(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)][n % 4], color=None)
            doc[0].add_rect_annot((350, 500, 500, 600)).update(fill_color=(1, 0, 1))
            doc.save(path)
        self.w.open_path(path)
        QTest.qWait(80)
        dialog = printing.PrintDialog(self.w)
        self.addCleanup(dialog.deleteLater)
        dialog.printer.setCurrentIndex(dialog.printer.findText(printing.TO_FILE))
        dialog.paper.setCurrentIndex(dialog.paper.findText("A4"))
        dialog.quality.setCurrentIndex(0)
        return dialog

    def output(self, dialog, name="out.pdf"):
        dialog.refresh()
        path = self.root/name
        self.assertTrue(dialog.run(str(path)))
        return pdf.open("pdf", path.read_bytes())

    def near(self, page, x, y, color):
        got = page.get_pixmap().pixel(x, y)
        self.assertTrue(all(abs(a-b) < 12 for a, b in zip(got, color)), (got, color))

    def test_actual_size_is_exact(self):
        dialog = self.colors()
        dialog.scale.setCurrentIndex(dialog.scale.findData("actual"))
        out = self.output(dialog)
        self.assertEqual(len(out), 4)
        self.assertAlmostEqual(out[0].rect.width, 595, delta=1)
        for x, y, color in ((103, 103, (255, 0, 0)), (297, 297, (255, 0, 0)), (96, 200, (255, 255, 255)), (304, 200, (255, 255, 255)), (420, 550, (255, 0, 255))):
            self.near(out[0], x, y, color)

    def test_gray_without_marks_and_several_per_sheet(self):
        dialog = self.colors()
        dialog.color.setCurrentIndex(1)
        dialog.marks.setChecked(False)
        dialog.margin.setValue(0)
        page = self.output(dialog)[0]
        self.assertEqual(len(set(page.get_pixmap().pixel(200, 200))), 1)
        self.near(page, 420, 550, (255, 255, 255))
        dialog.color.setCurrentIndex(0)
        dialog.per_sheet.setCurrentIndex(dialog.per_sheet.findData(4))
        out = self.output(dialog, "four.pdf")
        self.assertEqual(len(out), 1)
        for x, y, color in ((98, 98, (255, 0, 0)), (398, 98, (0, 255, 0)), (98, 522, (0, 0, 255)), (398, 522, (255, 255, 0))):
            self.near(out[0], x, y, color)

    def test_options_fit_in_their_column(self):
        dialog = self.colors()
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        QTest.qWait(50)
        area = dialog.findChild(QScrollArea)
        self.assertLessEqual(area.widget().width(), area.viewport().width())
        dialog.close()

    def test_booklet_and_choices(self):
        dialog = self.colors()
        dialog.per_sheet.setCurrentIndex(dialog.per_sheet.findData(0))
        out = self.output(dialog)
        self.assertEqual(len(out), 2)
        self.assertGreater(out[0].rect.width, out[0].rect.height)
        self.near(out[0], 140, 140, (255, 255, 0))        # Page 4 is left of page 1.
        self.near(out[0], 565, 140, (255, 0, 0))
        dialog.per_sheet.setCurrentIndex(0)
        dialog.which.setCurrentIndex(dialog.which.findData("custom"))
        dialog.custom.setText("7")
        dialog.refresh()
        self.assertFalse(dialog.ok.isEnabled())
        dialog.custom.setText("2-3")
        dialog.refresh()
        self.assertEqual([s[0][0] for s in dialog.sheets], [1, 2])

    def test_copies_without_help_from_the_printer(self):
        dialog = self.colors(3)
        dialog.refresh()

        class Plain:
            supportsMultipleCopies = staticmethod(lambda: False)
        with patch.object(dialog.copies, "isEnabled", return_value=True), patch.object(dialog, "double", return_value=False):
            dialog.copies.setValue(2)
            numbers = lambda: [s[0][0] if s else None for s in dialog.order(Plain)]
            self.assertEqual(numbers(), [0, 1, 2, 0, 1, 2])
            dialog.collate.setChecked(False)
            self.assertEqual(numbers(), [0, 0, 1, 1, 2, 2])
            with patch.object(dialog, "double", return_value=True):
                self.assertEqual(numbers(), [0, 1, 2, None, 0, 1, 2, None])


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_"):
        setattr(WindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
