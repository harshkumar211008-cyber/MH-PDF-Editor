"""Everyday tasks performed with the mouse and keyboard, as a person would."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import pymupdf as pdf
from PySide6.QtCore import Qt, QPoint, QPointF
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import objects
import theme
from main import Window, application, use_theme
from operations import create_field
from widgets import LEFT, SignatureDialog

ANSWER = QMessageBox.StandardButton


class EasyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        self.folder = TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.w = Window()
        self.w.error = lambda e: self.fail(str(e))
        self.w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.w.show()

    def tearDown(self):
        for session in self.w.sessions:
            session.doc.saved = session.doc.rev
        self.w.close()
        self.folder.cleanup()

    def make(self, name="bill.pdf", pages=3, text="Invoice total amount"):
        path = self.root/name
        with pdf.open() as doc:
            for n in range(pages):
                page = doc.new_page()
                page.insert_text((60, 100), f"{text} {n+1}", fontsize=16)
                page.insert_text((60, 130), "Second line here", fontsize=16)
            doc.save(path)
        return path

    def open(self, *args, **kwargs):
        path = self.make(*args, **kwargs)
        self.assertTrue(self.w.open_path(path))
        QTest.qWait(150)
        return path

    def at(self, x, y, page=0):
        return self.w.canvas.to_widget(page, x, y).toPoint()

    def drag(self, a, b, page=0):
        QTest.mousePress(self.w.canvas, LEFT, pos=self.at(*a, page))
        QTest.mouseMove(self.w.canvas, self.at((a[0]+b[0])/2, (a[1]+b[1])/2, page))
        QTest.mouseMove(self.w.canvas, self.at(*b, page))
        QTest.mouseRelease(self.w.canvas, LEFT, pos=self.at(*b, page))

    def type(self, text, key=Qt.Key.Key_Escape):
        QTest.keyClicks(self.w.canvas.editor, text)
        QTest.keyClick(self.w.canvas.editor, key)

    def items(self, page=0):
        return objects.listing(self.w.doc.pdf, self.w.doc.pdf[page])

    def test_typing_baseline(self):
        self.open(pages=1)
        for size in (12, 16, 24):
            with self.subTest(size=size):
                self.w.text_style["size"] = size
                self.w.new_text(0, QPointF(100, 210))
                editor = self.w.canvas.editor
                heights = set()
                for ch in "Hello my friend. " * 4:
                    QTest.keyClicks(editor, ch)
                    self.app.processEvents()
                    doc = editor.document()
                    first = doc.firstBlock()
                    top = doc.documentLayout().blockBoundingRect(first).top()
                    line = first.layout().lineAt(0)
                    heights.add(editor.y() + top + line.y() + line.ascent()
                                - editor.verticalScrollBar().value())
                self.w.canvas.cancel_text()
                self.assertEqual(len(heights), 1, heights)

    def test_table_roundtrip(self):
        self.open()
        self.assertIn("Table",self.w.commands)
        from grid_editor import Grid
        from PySide6.QtWidgets import QTableWidgetItem
        grid = Grid(self.w)
        grid.cells.setItem(0,0,QTableWidgetItem("Product"))
        grid.cells.setItem(1,0,QTableWidgetItem("Paper"))
        grid.cells.setCurrentCell(1,0)
        for axis in ("row","column"):
            grid.adjust(axis,True)
            grid.adjust(axis,False)
        self.assertEqual(grid.values()["cells"][1][0],"Paper")
        with patch.object(Grid,"exec",return_value=1),patch.object(Grid,"values",return_value=grid.values()):
            self.w.table()
        ref,box,meta,_ = self.items()[0]
        self.assertEqual(meta["kind"],"Table")
        grid.cells.item(1,0).setText("Ink")
        with patch.object(Grid,"exec",return_value=1),patch.object(Grid,"values",return_value=grid.values()):
            self.w.table(0,self.items()[0])
        self.assertEqual(self.items()[0][2]["cells"][1][0],"Ink")
        self.w.undo.click()
        self.assertEqual(self.items()[0][2]["cells"][1][0],"Paper")
        self.w.redo.click()
        with pdf.open(stream=self.w.doc.pdf.tobytes(),filetype="pdf") as saved:
            row = objects.listing(saved,saved[0])[0]
            self.assertEqual(row[2]["cells"][1][0],"Ink")
            self.assertEqual(row[1],box)
            self.assertNotEqual(saved[0].get_pixmap(annots=False).digest,saved[0].get_pixmap().digest)

    def test_installed_family(self):
        self.open()
        self.w.select("Text")
        picker = self.w.options.family
        self.assertGreater(picker.count(),3)
        index = picker.findData("Georgia")
        if index < 0:
            index = picker.findData("Arial")
        self.assertGreaterEqual(index,3)
        picker.setCurrentIndex(index)
        name = picker.currentData()
        self.w.options.bold.click()
        QTest.mouseClick(self.w.canvas,LEFT,pos=self.at(110,300))
        self.type("Family sample")
        meta = self.items()[0][2]
        self.assertEqual(meta["family"],name)
        with objects.artwork(meta,400,100) as art:
            with pdf.open(stream=art.tobytes(),filetype="pdf") as reopened:
                span = reopened[0].get_text("dict")["blocks"][0]["lines"][0]["spans"][0]
                self.assertIn(name,span["font"])
                self.assertIn("Bold",span["font"])

    def test_repeat_text(self):
        self.open()
        self.w.select("Text")
        c = self.w.canvas
        for i,word in enumerate(("First","Second","Third")):
            QTest.mouseClick(c,LEFT,pos=self.at(100,250+80*i))
            self.assertEqual(c.tool,"Text")
            self.assertIsNotNone(c.editor)
            QTest.keyClicks(c.editor,word)
            if i==1:
                QTest.keyClick(c.editor,Qt.Key.Key_Return,Qt.KeyboardModifier.ControlModifier)
                self.assertEqual(c.tool,"Text")
        QTest.keyClick(c.editor,Qt.Key.Key_Escape)
        self.assertEqual(c.tool,"Hand")
        self.assertCountEqual([item[2]["text"] for item in self.items()],["First","Second","Third"])

    def test_type_move_resize_restyle_and_delete_text(self):
        self.open()
        self.w.select("Text")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(100, 300))
        self.type("Paid in full")
        (xref, box, meta, _), = self.items()
        self.assertEqual(meta["text"], "Paid in full")
        self.assertEqual(self.w.canvas.selected, (0, xref))
        self.assertEqual(self.w.canvas.tool, "Hand")
        middle = ((box.x0+box.x1)/2, (box.y0+box.y1)/2)
        self.drag(middle, (middle[0]+80, middle[1]+120))
        (_, moved, _, _), = self.items()
        self.assertAlmostEqual(moved.x0-box.x0, 80, delta=2)
        self.assertAlmostEqual(moved.y0-box.y0, 120, delta=2)
        self.w.options.size.setValue(28)
        (_, bigger, meta, _), = self.items()
        self.assertEqual(meta["size"], 28)
        self.assertGreater(bigger.width, moved.width*1.7)
        QTest.mouseDClick(self.w.canvas, LEFT, pos=self.at(bigger.x0+10, bigger.y0+10))
        self.type(" today")
        self.assertEqual(self.items()[0][2]["text"], "Paid in full today")
        QTest.keyClick(self.w.canvas, Qt.Key.Key_Delete)
        self.assertEqual(self.items(), [])
        self.w.travel()
        self.assertEqual(len(self.items()), 1)

    def test_empty_text_leaves_no_change(self):
        self.open()
        self.w.select("Text")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(100, 300))
        QTest.keyClick(self.w.canvas.editor, Qt.Key.Key_Escape)
        self.assertFalse(self.w.doc.dirty)

    def test_typed_text_is_kept_when_saving_or_switching(self):
        path = self.open()
        self.w.select("Text")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(100, 300))
        QTest.keyClicks(self.w.canvas.editor, "Not lost")
        self.assertTrue(self.w.save())
        with pdf.open(path) as saved:
            self.assertIn("Not lost", saved[0].get_text())

    def test_resize_with_handle(self):
        self.open()
        self.w.select("Box")
        self.drag((100, 300), (200, 360))
        (_, box, _, _), = self.items()
        self.drag((box.x1, box.y1), (box.x1+60, box.y1+40))
        (_, new, _, _), = self.items()
        self.assertAlmostEqual(new.width-box.width, 60, delta=2)
        self.assertAlmostEqual(new.x0, box.x0, delta=.1)

    def test_select_words_copy_and_highlight(self):
        self.open()
        self.drag((65, 95), (120, 125))
        self.assertEqual(self.w.canvas.picked_text().split("\n")[0], "Invoice total amount 1")
        QTest.keyClick(self.w.canvas, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        self.assertIn("Invoice total", QApplication.clipboard().text())
        QTest.mouseClick(self.w.options.high, LEFT)
        self.assertEqual([i[3] for i in self.items()], ["Highlight"])
        self.assertIsNone(self.items()[0][2])

    def test_crop_markup_and_properties_survive_save_as(self):
        import studio
        from PySide6.QtWidgets import QLineEdit
        original = self.open("markup.pdf",pages=1)
        before = original.read_bytes()
        for mode, y in (("Underline",97),("Strike",127)):
            self.w.select(mode)
            self.drag((65,y),(150,y))
        def title(sheet):
            sheet.findChildren(QLineEdit)[0].setText("Sample review")
            return 1
        with patch.object(studio.Sheet, "exec", title):
            self.w.properties()
        self.w.extra_area("Crop",pdf.Rect(20,40,390,510),None,1)
        self.assertEqual(self.w.doc.page.rect,pdf.Rect(0,0,370,470))
        self.w.undo.click()
        self.assertEqual(self.w.doc.page.rect,pdf.Rect(0,0,595,842))
        self.w.redo.click()
        destination = self.root/"reviewed.pdf"
        with patch.object(self.w,"destination",return_value=str(destination)):
            self.assertTrue(self.w.save_as())
        self.assertEqual(original.read_bytes(),before)
        with pdf.open(destination) as saved:
            self.assertEqual(saved.metadata["title"],"Sample review")
            self.assertEqual(saved[0].cropbox,pdf.Rect(20,40,390,510))
            page = saved[0]
            self.assertEqual([a.type[0] for a in page.annots()],
                             [pdf.PDF_ANNOT_UNDERLINE,pdf.PDF_ANNOT_STRIKE_OUT])

    def test_highlight_tool_follows_words(self):
        self.open()
        self.w.select("Highlight")
        self.drag((65, 97), (150, 97))
        (_, box, meta, kind), = self.items()
        self.assertEqual((kind, meta), ("Highlight", None))
        self.assertLess(box.height, 32)

    def test_scrolling_changes_page_and_clicks_land_on_later_pages(self):
        self.open(pages=5)
        bar = self.w.area.verticalScrollBar()
        self.assertGreater(bar.maximum(), 2000)
        bar.setValue(round(self.w.canvas.boxes[3].top()))
        self.assertEqual(self.w.doc.index, 3)
        self.assertEqual(self.w.number.value(), 4)
        self.w.select("Text")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(100, 300, 3))
        place = bar.value()
        self.type("On page four")
        self.assertEqual(len(self.items(3)), 1)
        self.assertAlmostEqual(bar.value(), place, delta=3)
        self.w.go(0)
        self.assertEqual((self.w.doc.index, bar.value() < 40), (0, True))

    def test_edit_text_keeps_font_and_can_be_dragged(self):
        path = self.root/"font.pdf"
        with pdf.open() as doc:
            doc.new_page().insert_text((60, 100), "Total 500", fontname="F0",
                                       fontfile=r"C:\Windows\Fonts\georgia.ttf", fontsize=20)
            doc.subset_fonts()
            doc.save(path)
        self.w.open_path(path)
        QTest.qWait(120)
        self.w.select("Edit")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(80, 94))
        self.assertEqual(self.w.canvas.editor.toPlainText(), "Total 500")
        self.w.canvas.editor.selectAll()
        self.type("Final 987", Qt.Key.Key_Escape)
        span = self.w.canvas.spans(0)[0]
        self.assertEqual(span["text"], "Final 987")
        self.assertIn("Georgia", span["font"])
        self.assertAlmostEqual(span["size"], 20, delta=.1)
        self.drag((80, 94), (180, 194))
        span = self.w.canvas.spans(0)[0]
        self.assertAlmostEqual(span["origin"][0], 160, delta=2)
        self.assertAlmostEqual(span["origin"][1], 200, delta=2)
        self.assertIn("Georgia", span["font"])

    def test_fill_form_directly_with_tab_and_checkbox(self):
        self.w.blank()
        page = self.w.doc.page
        create_field(page, pdf.Rect(60, 80, 260, 105), "Text field", "Name")
        create_field(page, pdf.Rect(60, 120, 260, 145), "Text field", "City")
        create_field(page, pdf.Rect(60, 160, 80, 180), "Checkbox", "Agree")
        self.w.sync(True)
        QTest.qWait(120)
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(100, 92))
        self.type("Asha", Qt.Key.Key_Tab)
        self.type("Pune", Qt.Key.Key_Return)
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(70, 170))
        values = {f.field_name: f.field_value for f in self.w.doc.page.widgets()}
        self.assertEqual((values["Name"], values["City"]), ("Asha", "Pune"))
        self.assertNotIn(values["Agree"], ("Off", "", None, False))
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(70, 170))
        self.assertEqual({f.field_name: f.field_value for f in self.w.doc.page.widgets()}["Agree"], "Off")

    def test_signature_is_saved_placed_and_proportional(self):
        dialog = SignatureDialog(self.w, self.w.data.root/"Signatures")
        dialog.tabs.setCurrentIndex(1)
        dialog.name.setText("Asha Rao")
        dialog.keep.setChecked(True)
        dialog.apply()
        self.assertTrue(dialog.result_data)
        again = SignatureDialog(self.w, self.w.data.root/"Signatures")
        self.assertEqual(again.saved.count(), 2)
        self.open()
        canvas = self.w.canvas
        canvas.tool, canvas.data = "Sign", dialog.result_data
        canvas.overlay.loadFromData(dialog.result_data)
        QTest.mouseMove(canvas, self.at(300, 500))
        QTest.mouseClick(canvas, LEFT, pos=self.at(300, 500))
        (_, box, meta, _), = self.items()
        self.assertEqual(meta["kind"], "Sign")
        self.assertAlmostEqual(box.width/box.height, canvas_ratio(dialog.result_data), delta=.05)
        self.drag((box.x1, box.y1), (box.x1+50, box.y1+5))
        (_, new, _, _), = self.items()
        self.assertAlmostEqual(new.width/new.height, box.width/box.height, delta=.05)

    def test_photo_signature_removes_paper(self):
        from widgets import photo_signature
        photo = QImage(300, 120, QImage.Format.Format_RGB888)
        photo.fill(QColor(226, 222, 214))
        for x in range(60, 240):
            for y in range(55, 62):
                photo.setPixelColor(x, y, QColor(20, 30, 90))
        photo.save(str(self.root/"sign.png"))
        result = QImage.fromData(photo_signature(self.root/"sign.png"))
        self.assertEqual(result.pixelColor(5, 5).alpha(), 0)
        self.assertGreater(result.pixelColor(150, 58).alpha(), 220)

    def test_stamps_are_transparent_and_stay_in_their_box(self):
        from stamps import draw_stamp, StampDialog
        for shape in ("Round", "Rectangle"):
            image = QImage.fromData(draw_stamp(shape, "MH LOGISTICS PRIVATE LIMITED", "22 DEC 2026", "PUNE"))
            self.assertEqual(image.pixelColor(1, 1).alpha(), 0)
            inked = sum(image.pixelColor(x, y).alpha() > 120 for x in range(0, image.width(), 6) for y in range(0, image.height(), 6))
            self.assertGreater(inked, 300)
        with self.assertRaises(ValueError):
            draw_stamp("Round")
        dialog = StampDialog(self.w, self.w.settings)
        dialog.top.setText("MH Logistics")
        dialog.apply()
        self.assertEqual(StampDialog(self.w, self.w.settings).top.text(), "MH Logistics")

    def test_save_overwrites_with_backup_and_detects_outside_changes(self):
        path = self.open()
        original = path.read_bytes()
        self.w.rotate()
        self.assertTrue(self.w.save())
        with pdf.open(path) as saved:
            self.assertEqual(saved[0].rotation, 90)
        backup, = [p for p in (self.w.data.root/"Backups").glob("bill (*") if p.read_bytes() == original]
        self.assertFalse(self.w.doc.dirty)
        self.w.rotate()
        path.write_bytes(original+b"\n")
        with patch.object(QMessageBox, "question", return_value=ANSWER.No) as asked:
            self.assertFalse(self.w.save())
            self.assertEqual(asked.call_count, 1)
        self.assertEqual(path.read_bytes(), original+b"\n")
        backup.unlink()

    def test_save_as_current_path_respects_outside_changes(self):
        path = self.open("draft.pdf", pages=1)
        self.w.rotate()
        replacement = self.make("other.pdf", pages=2, text="Newer revision").read_bytes()
        path.write_bytes(replacement)
        with patch.object(self.w, "destination", return_value=str(path)), \
                patch.object(QMessageBox, "question", return_value=ANSWER.No) as prompt:
            self.assertFalse(self.w.save_as())
            self.assertIn("another program", prompt.call_args.args[2])
        self.assertEqual(path.read_bytes(), replacement)
        self.assertTrue(self.w.doc.dirty)
        self.assertEqual(self.w.doc.page.rotation, 90)
        copy = self.root/"separate.pdf"
        with patch.object(self.w, "destination", return_value=str(copy)):
            self.assertTrue(self.w.save_as())
        with pdf.open(copy) as saved:
            self.assertEqual(saved[0].rotation, 90)
        self.assertEqual(path.read_bytes(), replacement)

    def test_save_as_replace_denied_preserves_both_files_and_draft(self):
        import os
        original = self.open("source.pdf",pages=1)
        target = self.make("existing.pdf",pages=2,text="Keep this version")
        before = original.read_bytes(),target.read_bytes()
        self.w.rotate()
        with patch.object(self.w,"destination",return_value=str(target)), \
                patch.object(self.w,"error") as error, patch("document.os",wraps=os) as filesystem:
            filesystem.replace.side_effect = PermissionError("Destination in use")
            self.assertFalse(self.w.save_as())
            filesystem.replace.assert_called_once()
            temp, destination = filesystem.replace.call_args.args
            self.assertEqual(destination,target)
            self.assertFalse(temp.exists())
            self.assertIn(target.name,str(error.call_args.args[0]))
        self.assertEqual((original.read_bytes(),target.read_bytes()),before)
        self.assertEqual(self.w.path,original.resolve())
        self.assertTrue(self.w.doc.dirty)
        self.assertEqual(self.w.doc.page.rotation,90)
        self.w.undo.click()
        self.assertEqual(self.w.doc.page.rotation,0)
        self.w.redo.click()
        retry = self.root/"retry.pdf"
        with patch.object(self.w,"destination",return_value=str(retry)):
            self.assertTrue(self.w.save_as())
        with pdf.open(retry) as saved:
            self.assertEqual(saved[0].rotation,90)
        self.assertEqual((original.read_bytes(),target.read_bytes()),before)

    def test_save_rejects_unencrypted_temporary_output(self):
        source = self.open("original.pdf", pages=1)
        target = self.make("existing.pdf", pages=2, text="Keep this version")
        before = source.read_bytes(), target.read_bytes()
        self.w.rotate()
        checked = []
        real_open = pdf.open
        def lose_encryption(*args, **kwargs):
            if args and isinstance(args[0], Path) and args[0].suffix == ".tmp":
                temp = args[0]
                self.assertEqual(temp.parent.resolve(), self.root.resolve())
                checked.append(temp)
                # Simulate a writer returning a valid PDF with the right page count
                # but without the requested password protection.
                temp.write_bytes(self.w.doc.pdf.tobytes())
            return real_open(*args, **kwargs)
        with patch.object(self.w, "destination", return_value=str(target)), \
                patch.object(self.w, "error") as error, patch.object(pdf, "open", side_effect=lose_encryption):
            self.assertFalse(self.w.save("fixture-only"))
            self.assertIn("Password verification failed", str(error.call_args.args[0]))
        self.assertEqual(len(checked), 1)
        self.assertFalse(checked[0].exists())
        self.assertEqual((source.read_bytes(), target.read_bytes()), before)
        self.assertTrue(self.w.doc.dirty)
        self.assertEqual(self.w.path, source.resolve())
        retry = self.root/"protected-copy.pdf"
        with patch.object(self.w, "destination", return_value=str(retry)):
            self.assertTrue(self.w.save("fixture-only"))
        with pdf.open(retry) as saved:
            self.assertTrue(saved.needs_pass)
            self.assertTrue(saved.authenticate("fixture-only"))
            self.assertEqual(saved[0].rotation, 90)
        self.assertEqual((source.read_bytes(), target.read_bytes()), before)

    def test_tabs_keep_documents_separate(self):
        first = self.open("one.pdf", text="First file")
        second = self.open("two.pdf", text="Second file")
        self.w.rotate()
        self.assertEqual(self.w.files.count(), 2)
        self.w.open_path(first)
        self.assertEqual((self.w.files.count(), self.w.path.name, self.w.doc.dirty), (2, "one.pdf", False))
        self.assertIn("First", self.w.doc.page.get_text())
        self.w.show_home()
        self.assertIsNone(self.w.doc)
        QTest.mouseClick(self.w.files, LEFT, pos=self.w.files.tabRect(1).center()-QPoint(12, 0))
        self.assertEqual((self.w.path.name, self.w.doc.page.rotation), (second.name, 90))
        with patch.object(QMessageBox, "question", return_value=ANSWER.Cancel):
            self.w.close_file()
        self.assertEqual(self.w.files.count(), 2)
        with patch.object(QMessageBox, "question", return_value=ANSWER.Discard):
            self.w.close_file()
        self.assertEqual(self.w.path.name, "one.pdf")

    def test_crash_recovery_restores_unsaved_work(self):
        path = self.open()
        self.w.doc.change(lambda: self.w.doc.page.insert_text((60, 400), "Unsaved work"))
        self.w.autosave()
        self.w.writer.submit(lambda: None).result()
        self.w.recovery.lock.unlock()      # What Windows does when a program crashes.
        other = Window(data=self.w.data)
        item, = other.recovery.abandoned()
        self.assertTrue(other.recover(item))
        self.assertIn("Unsaved work", other.doc.page.get_text())
        self.assertTrue(other.doc.dirty)
        self.assertEqual(other.path, path.resolve())
        other.writer.submit(lambda: None).result()
        self.assertEqual(len(list(other.recovery.folder.glob("*.pdf"))), 1)
        other.doc.saved = other.doc.rev
        other.close()
        self.assertFalse(other.recovery.folder.exists())

    def test_recovery_copy_of_protected_file_stays_protected(self):
        self.open()
        self.w.doc.password = "example-pass"
        self.w.rotate()
        self.w.autosave()
        self.w.writer.submit(lambda: None).result()
        copy, = self.w.recovery.folder.glob("*.pdf")
        with pdf.open(copy) as doc:
            self.assertTrue(doc.needs_pass)
            self.assertTrue(doc.authenticate("example-pass"))
        for note in self.w.recovery.folder.glob("*.json"):
            self.assertNotIn("example-pass", note.read_text())

    def test_redaction_removes_marks_and_their_text(self):
        path = self.open()
        self.w.select("Text")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(100, 300))
        self.type("Secret 4321")
        self.w.doc.change(lambda: self.w.doc.page.add_text_annot((110, 300), "Hidden remark"))
        self.w.sync()
        self.w.select("Redact")
        with patch.object(QMessageBox, "question", return_value=ANSWER.Yes):
            self.drag((90, 270), (300, 340))
        self.assertTrue(self.w.save())
        path.read_bytes()
        with pdf.open(path) as saved:
            self.assertNotIn("4321", saved[0].get_text())
            for xref in range(1, saved.xref_length()):
                raw = saved.xref_object(xref)+str(saved.xref_stream(xref) or b"")
                self.assertNotIn("4321", raw)
                self.assertNotIn("Hidden remark", raw)
            self.assertIn("Invoice", saved[0].get_text())

    def test_dark_mode_keeps_open_documents(self):
        self.open()
        self.w.rotate()
        try:
            self.w.toggle_theme()
            self.w = self.app.main_window
            self.w.error = lambda e: self.fail(str(e))
            self.assertEqual(theme.mode, "dark")
            self.assertEqual((self.w.doc.page.rotation, self.w.doc.dirty), (90, True))
            self.w.travel()
            self.assertFalse(self.w.doc.dirty)
        finally:
            use_theme("light")

    def test_lock_then_unlock(self):
        self.open()
        locked, unlocked = self.root/"locked.pdf", self.root/"unlocked.pdf"
        self.w.destination = lambda _: str(locked)
        self.assertTrue(self.w.save("example-pass"))
        with pdf.open(locked) as doc:
            self.assertTrue(doc.needs_pass)
        self.w.destination = lambda _: str(unlocked)
        self.assertTrue(self.w.unlock())
        with pdf.open(unlocked) as doc:
            self.assertFalse(doc.needs_pass)
            self.assertIn("Invoice", doc[0].get_text())
        with pdf.open(locked) as doc:
            self.assertTrue(doc.needs_pass)

    def test_wide_page_does_not_push_others_off_center(self):
        path = self.root/"mixed.pdf"
        with pdf.open() as doc:
            doc.new_page()
            doc.new_page(width=1400, height=600)
            doc.save(path)
        self.w.open_path(path)
        QTest.qWait(200)
        view = self.w.area.viewport().width()
        left = self.w.canvas.boxes[0].left()-self.w.area.horizontalScrollBar().value()
        self.assertGreater(left, 0)
        self.assertLess(left+self.w.canvas.boxes[0].width(), view)

    def test_options_bar_stays_clear_of_the_selected_item(self):
        self.open()
        view = self.w.area
        spot = self.w.canvas.mapFrom(view, QPoint(view.width()//2, view.height()-45))
        self.w.select("Text")
        QTest.mouseClick(self.w.canvas, LEFT, pos=spot)
        self.type("Near the bottom edge")
        bar, canvas = self.w.options, self.w.canvas
        item = canvas.area_of(0, canvas.selected_item()[1]).toRect().translated(canvas.mapTo(view, QPoint(0, 0)))
        self.assertFalse(bar.isHidden())
        self.assertFalse(bar.geometry().intersects(item))

    def test_zoom_keeps_the_point_under_the_mouse(self):
        self.open(pages=4)
        self.w.go(2)
        spot = self.w.canvas.to_widget(2, 200, 300)
        bars = self.w.area.horizontalScrollBar(), self.w.area.verticalScrollBar()
        before = spot.y()-bars[1].value()
        self.w.zoom(1.5, anchor=QPointF(spot))
        after = self.w.canvas.to_widget(2, 200, 300).y()-bars[1].value()
        self.assertAlmostEqual(before, after, delta=2)


def canvas_ratio(data):
    image = QImage.fromData(data)
    return image.width()/image.height()


if __name__ == "__main__":
    unittest.main(verbosity=2)
