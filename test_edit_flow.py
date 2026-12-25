"""Open, edit and reopen PDF text and photographed words through the actual window."""
import unittest
from unittest.mock import patch

import pymupdf as pdf
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

import studio
import reading
from test_easy import EasyTests, LEFT


class EditFlowTests(EasyTests):
    def sample(self, mode):
        path = self.root/(mode+".pdf")
        with pdf.open() as doc, pdf.open() as original:
            page = doc.new_page(width=360, height=180)
            source = original.new_page(width=360, height=180)
            source.insert_text((32,46),"Invoice total 2500",fontsize=14)
            source.insert_text((32,76),"Keep original",fontsize=14)
            if mode in ("double", "overlap"):
                page.insert_text((32,46), "Invoice total 2500", fontsize=14)
                page.insert_text((32.15,46), "Invoice total 2500" if mode=="double" else "Unrelated label", fontsize=14)
                page.insert_text((32,76), "Keep original", fontsize=14)
            else:
                if mode=="mixed":
                    page = doc.new_page(width=420,height=300)
                    page.insert_text((30,38),"Existing heading")
                    area = pdf.Rect(30,80,390,260)
                else:
                    area = page.rect
                page.insert_image(area, pixmap=source.get_pixmap(dpi=200))
            doc.save(path)
        self.assertTrue(self.w.open_path(path))
        QTest.qWait(100)
        return path

    def replace(self, path, number=0):
        w = self.w
        self.assertIsNotNone(w.canvas.editor)
        self.assertIn("2500", w.canvas.editor.toPlainText())
        before = w.doc.pdf[number].get_pixmap().digest
        w.canvas.editor.selectAll()
        QTest.keyClicks(w.canvas.editor, "Invoice total 3600")
        w.options.done.click()
        self.assertIsNone(w.canvas.editor)
        self.assertTrue(w.save())
        with pdf.open(path) as reopened:
            page = reopened[number]
            text = page.get_text()
            self.assertIn("3600", text)
            self.assertNotIn("2500", text)
            self.assertIn("Keep original", text)
            self.assertNotEqual(before, page.get_pixmap().digest)
            if number:
                self.assertEqual(text.count("Existing heading"), 1)
                self.assertFalse(reading.photo_regions(page))

    def test_repeated_scan_layers_preserve_overlapping_heading(self):
        self.check_overlapping_heading(0)

    def test_hindi_paragraph_wrap_and_undo(self):
        self.check_paragraph("पुस्तकालय में नई किताबें आई हैं। सभी पाठक अपनी पसंद की किताब चुन सकते हैं और उसे घर ले जा सकते हैं।")

    def test_hindi_marks_fit_between_neighbors(self):
        import paragraphs, lettering
        parts = [(35, 50, "किताबें", "nirmala", 14, 0)]
        result, = paragraphs.fit_scan_row(parts, 39.4, 52.8)
        x,y,word,font,size,color = result
        bounds = lettering.outline(font, word)[0].boundingRect()
        self.assertGreaterEqual(y+bounds.top()*size/lettering.UNIT,39.39)
        self.assertLessEqual(y+bounds.bottom()*size/lettering.UNIT,52.81)
        with self.assertRaises(paragraphs.NoRoom):
            paragraphs.fit_scan_row(parts, 45, 48)

    def test_scanned_paragraph_wrap_and_undo(self):
        self.check_paragraph("The new paragraph wraps across several lines and keeps the nearby footer in the same place.")

    def check_paragraph(self, replacement):
        from PySide6.QtWidgets import QDialog, QSpinBox, QCheckBox, QPlainTextEdit, QDialogButtonBox
        path = self.root/"practice.pdf"
        with pdf.open() as source, pdf.open() as doc:
            pg = source.new_page(width=430, height=245)
            pg.draw_rect(pg.rect, color=None, fill=(.84,.81,.76))
            for i, line in enumerate(("A scanned paragraph begins on this line.",
                                      "The next sentence continues underneath.",
                                      "A third line of text ends the paragraph.")):
                pg.insert_text((40,70+23*i), line, fontsize=14)
            pg.insert_text((40,180), "Keep this footer", fontsize=14)
            page = doc.new_page(width=430,height=245)
            page.insert_image(page.rect, pixmap=pg.get_pixmap(dpi=220))
            other = pdf.Rect(0,150,430,245)
            unchanged = page.get_pixmap(clip=other).digest
            doc.save(path)
        w = self.w
        self.assertTrue(w.open_path(path))
        QTest.qWait(100)
        w.select("Edit")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            QTest.mouseClick(w.canvas, LEFT, pos=self.at(80,65))
        self.assertTrue(w.options.lines.isVisible())
        revision = w.doc.rev

        def exercise(dialog):
            box = dialog.findChild(QPlainTextEdit)
            count = dialog.findChild(QSpinBox)
            count.setValue(3)
            self.assertEqual(len(box.toPlainText().splitlines()), 3)
            ok = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
            box.setPlainText("One line")
            ok.click()
            self.assertEqual(w.doc.rev, revision)
            dialog.findChild(QCheckBox).setChecked(True)
            box.setPlainText("overflow "*100)
            ok.click()
            self.assertEqual(w.doc.rev, revision)
            box.setPlainText(replacement)
            ok.click()
            from PySide6.QtWidgets import QLabel
            self.assertTrue(dialog.result(), dialog.findChildren(QLabel)[-1].text())
            return dialog.result()
        with patch.object(QDialog, "exec", exercise):
            w.edit_scan_lines()
        self.assertIsNone(w.canvas.editor)
        w.travel()
        self.assertEqual(w.doc.rev, revision)
        w.travel(True)
        self.assertTrue(w.save())
        with pdf.open(path) as saved:
            page = saved[0]
            self.assertEqual(page.get_pixmap(clip=other).digest, unchanged)
            self.assertTrue(page.search_for("Keep this footer"))
            self.assertFalse(page.search_for("underneath"))
            words = [v for v in page.get_text("words") if v[3] < 150]
            self.assertEqual([v[4] for v in words], replacement.split())
            self.assertEqual(len({round(v[3]) for v in words}),3)

    def test_centered_scan_boxes_with_overlapping_heights(self):
        import paragraphs
        from types import SimpleNamespace
        def row(width, top, bottom):
            x = (400-width)/2
            rect = pdf.Rect(x,top,x+width,bottom)
            char = dict(c="A",x0=x,x1=x+width,y0=top,y1=bottom)
            style = dict(name="arial", bold=False, print="A", size=12, gap=4, extra=0)
            return dict(chars=[char], size=12, text="A", display=rect, scan=True,
                        look=dict(words=[dict(x=x)],styles=[style],paper=(198,194,181)))
        rows = [row(78,30,50),row(140,40,70),row(270,60,75)]
        page = SimpleNamespace(rect=pdf.Rect(0,0,400,600))
        with patch.object(paragraphs,"items",return_value=[rows[2],rows[1],rows[1],rows[0]]):
            self.assertEqual(paragraphs.scan_neighbors(page,rows[0]),rows)
        text = "TEST COPY. This sample paragraph checks the available width."
        lines = paragraphs.scan_layout(page,rows,text,True)
        self.assertEqual(lines[0],"TEST COPY.")
        self.assertTrue(all(lines))
        self.assertEqual(" ".join(lines),text)

    def test_mixed_scan_replacement_uses_matching_script(self):
        import paragraphs
        hindi = dict(name="nirmala",bold=False,color=11,size=12,print="\u0928\u093e\u092e",gap=3)
        latin = dict(name="arialbold",bold=True,color=22,size=12,print="Sample",gap=5)
        fitted = paragraphs.scan_style([hindi,latin],0,"Editor")
        self.assertEqual((fitted["name"],fitted["color"],fitted["gap"]),("arialbold",22,3))
        self.assertEqual(hindi["color"],11)

    def test_rotated_overlapping_heading(self):
        for turn in (90, 180, 270):
            with self.subTest(turn=turn):
                self.check_overlapping_heading(turn)

    def test_tinted_scan_remains_editable(self):
        self.check_overlapping_heading(0, tinted=True)
        self.check_overlapping_heading(90, tinted=True)

    def test_longer_word_and_full_line_on_tinted_scan(self):
        self.check_overlapping_heading(0, tinted=True, longer=True)

    def test_longer_word_stops_at_table_rule(self):
        self.check_overlapping_heading(0, tinted=True, longer=True, rule=True)

    def check_overlapping_heading(self, turn, tinted=False, longer=False, rule=False):
        errors = []
        self.w.error = errors.append
        path = self.root/f"overlapping-scan-{turn}.pdf"
        with pdf.open() as source, pdf.open() as doc:
            original = source.new_page(width=360, height=180)
            if tinted:
                original.draw_rect(original.rect, color=None, fill=(.86,.81,.78))
            if rule:
                original.draw_line((110,35), (110,100), width=1.5)
            original.insert_text((50, 75), "Marks", fontsize=16)
            original.insert_text((210, 140), "Marks", fontsize=16)
            width, height = (180, 360) if turn in (90, 270) else (360, 180)
            page = doc.new_page(width=width, height=height)
            page.set_rotation(turn)
            page.insert_image(page.rect * page.derotation_matrix, pixmap=original.get_pixmap(dpi=240), rotate=turn)
            data, area, dpi = reading.picture(page)
            layer = reading.read(data, "eng", dpi)
            other = pdf.Rect(180, 110, 360, 180)
            unchanged = page.get_pixmap(clip=other).digest
            page.insert_text(pdf.Point(30, 90) * page.derotation_matrix, "Background", fontsize=38, render_mode=3, rotate=turn)
            for _ in range(3):
                reading.place(page, layer, area)
            doc.save(path)
        self.assertTrue(self.w.open_path(path))
        QTest.qWait(100)
        self.w.select("Edit")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(70, 69))
        self.assertEqual(self.w.canvas.editor.toPlainText(), "Marks")
        self.w.canvas.editor.selectAll()
        replacement = "DEMONSTRATION LINE" if longer else "TEST"
        QTest.keyClicks(self.w.canvas.editor, replacement)
        self.w.options.done.click()
        if errors:
            self.w.canvas.discard_edit()
        if rule:
            self.assertTrue(errors)
            self.assertIn("nearby content", str(errors[0]))
            self.assertFalse(self.w.doc.dirty)
            self.assertTrue(self.w.doc.pdf[0].search_for("Marks"))
            return
        self.assertEqual(errors, [])
        self.assertIsNone(self.w.canvas.editor)
        self.assertTrue(self.w.save())
        with pdf.open(path) as saved:
            page = saved[0]
            self.assertEqual(page.rotation, turn)
            self.assertEqual(page.get_pixmap(clip=other).digest, unchanged)
            self.assertIn("Background", page.get_text())
            self.assertTrue(page.search_for(replacement))
            self.assertFalse(page.search_for("Marks", clip=pdf.Rect(0,0,150,100) * page.derotation_matrix))
            self.assertTrue(page.search_for("Marks", clip=pdf.Rect(180,110,360,180) * page.derotation_matrix))

        if tinted:
            with pdf.open(path) as saved:
                page = saved[0]
                self.assertGreater(len(page.get_images()), 1)
                area = pdf.Rect(48, 60, 101, 79)
                sample = page.get_pixmap(clip=area, matrix=pdf.Matrix(3,3), colorspace=pdf.csGRAY)
                self.assertGreater(sum(35 < v < 160 for v in sample.samples), 80)
            reopened = self.root/f"reopened-{turn}.pdf"
            reopened.write_bytes(path.read_bytes())
            self.assertTrue(self.w.open_path(reopened))
            QTest.qWait(100)
            self.w.select("Edit")
            QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(65, 69))
            self.assertEqual(self.w.canvas.editor.toPlainText(), replacement)
            self.w.canvas.editor.selectAll()
            second = "SAMPLE WORD TEST" if longer else "EDIT"
            QTest.keyClicks(self.w.canvas.editor, second)
            self.w.options.done.click()
            self.assertEqual(errors, [])
            self.assertTrue(self.w.save())
            with pdf.open(reopened) as saved:
                page = saved[0]
                self.assertTrue(page.search_for(second))
                if longer:
                    tokens = [w for w in page.get_text("words") if w[4] in second.split()]
                    self.assertEqual([w[4] for w in tokens], second.split())
                    for left, right in zip(tokens, tokens[1:]):
                        self.assertGreater(right[0]-left[2], 4)
                self.assertFalse(page.search_for(replacement))
                self.assertIn("Background", page.get_text())
                self.assertEqual(page.get_pixmap(clip=other).digest, unchanged)

    def test_edit_shared_ocr_preserves_other_page(self):
        path = self.root/"shared-scan.pdf"
        with pdf.open() as source, pdf.open() as doc:
            original = source.new_page(width=360, height=180)
            original.insert_text((50, 75), "Library", fontsize=16)
            page = doc.new_page(width=360, height=180)
            page.insert_image(page.rect, pixmap=original.get_pixmap(dpi=240))
            data, area, dpi = reading.picture(page)
            reading.place(page, reading.read(data, "eng", dpi), area)
            doc.fullcopy_page(0)
            doc.save(path, garbage=3)
        self.assertTrue(self.w.open_path(path))
        QTest.qWait(100)
        doc = self.w.doc.pdf
        shared = {x[0] for x in doc[0].get_xobjects()} & {x[0] for x in doc[1].get_xobjects()}
        self.assertTrue(any(b"3 Tr" in doc.xref_stream(ref) for ref in shared))
        before = doc[1].get_pixmap().digest
        self.w.select("Edit")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(70,69))
        self.assertEqual(self.w.canvas.editor.toPlainText(), "Library")
        self.w.canvas.editor.selectAll()
        QTest.keyClicks(self.w.canvas.editor, "Reading")
        self.w.options.done.click()
        self.assertIsNone(self.w.canvas.editor)
        self.assertIn("Library", self.w.doc.pdf[1].get_text())
        self.w.undo.click()
        self.assertIn("Library", self.w.doc.pdf[0].get_text())
        self.w.redo.click()
        self.assertTrue(self.w.save())
        with pdf.open(path) as saved:
            self.assertIn("Reading", saved[0].get_text())
            self.assertNotIn("Library", saved[0].get_text())
            self.assertEqual(saved[1].get_text().strip(), "Library")
            self.assertEqual(before, saved[1].get_pixmap().digest)

    def test_double_printed_text(self):
        path = self.sample("double")
        self.w.select("Edit")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(54,41))
        self.replace(path)

    def test_cancel_overlap_then_save_earlier_changes(self):
        path = self.sample("overlap")
        self.w.select("Box")
        self.drag((30,100),(110,130))
        self.w.select("Edit")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(54,41))
        self.w.canvas.editor.selectAll()
        QTest.keyClicks(self.w.canvas.editor, "Changed")
        errors = []
        self.w.error = errors.append
        self.assertFalse(self.w.save())
        self.assertIn("overlap", str(errors[0]))
        self.assertEqual(self.w.canvas.editor.toPlainText(), "Changed")
        self.assertTrue(self.w.options.cancel_edit.isVisible())
        self.w.options.cancel_edit.click()
        self.assertIsNone(self.w.canvas.editor)
        self.assertTrue(self.w.save())
        with pdf.open(path) as saved:
            self.assertIn("Unrelated label", saved[0].get_text())
            self.assertIn("2500", saved[0].get_text())
            self.assertNotIn("Changed", saved[0].get_text())
            self.assertTrue(list(saved[0].annots()))

    def test_edit_tool_reads_and_edits_photo_in_one_click(self):
        path = self.sample("scan")
        self.w.select("Edit")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(54,41))
        self.replace(path)
        # Read the pixels independently to check the visible result as well as the text layer.
        with pdf.open(path) as saved:
            data, _, dpi = reading.picture(saved[0])
            with pdf.open("pdf", reading.read(data, "eng", dpi)) as visible:
                self.assertIn("3600", visible[0].get_text())
                self.assertNotIn("2500", visible[0].get_text())

    def test_double_click_unread_photo(self):
        path = self.sample("scan")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            QTest.mouseDClick(self.w.canvas, LEFT, pos=self.at(54,41))
        self.replace(path)

    def test_read_scans_on_mixed_page_then_double_click(self):
        path = self.sample("mixed")
        w = self.w
        def choose(dialog):
            dialog.range.setText("2")
            dialog.accept()
            from PySide6.QtWidgets import QLabel
            self.assertTrue(dialog.result(), dialog.findChildren(QLabel)[-1].text())
            return dialog.result()
        with patch.object(studio.Sheet, "exec", choose):
            w.recognize_text()
        self.assertEqual(w.doc.index, 1)
        self.assertEqual(w.canvas.tool, "Edit")
        self.assertIn("2500", w.doc.page.get_text())
        w.select("Hand")
        QTest.mouseDClick(w.canvas, LEFT, pos=self.at(84,121,page=1))
        self.replace(path, 1)


for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(EditFlowTests):
        setattr(EditFlowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()

