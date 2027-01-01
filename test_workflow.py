"""Regression checks for the tool launcher and recent-document navigation."""
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from PySide6.QtCore import Qt,QSettings,QTimer,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit
import pymupdf as pdf
from main import Window,application
from desktop_workflow import RecentFiles,ToolSearch


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()
        cls.app.setProperty("testMode",True)

    def test_launcher_filters_aliases_and_opens_correct_tool(self):
        window = Window()
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        window.blank()
        def choose_draw():
            dialog=self.app.activeModalWidget()
            self.assertIsInstance(dialog,ToolSearch)
            dialog.query.setText("ocr")
            self.assertEqual(dialog.result.count(),1)
            dialog.query.setText("Draw")
            dialog.select()
        QTimer.singleShot(60,choose_draw)
        window.tool_search()
        self.assertEqual(window.canvas.tool,"Draw")
        self.assertTrue(window.tabs["Comment"].isChecked())
        window.doc.saved=window.doc.rev
        window.close()

    def test_no_matches_and_keyboard_selection(self):
        window=Window()
        dialog=ToolSearch(window,window.command_catalog())
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        dialog.query.setText("nonexistent feature abcdef")
        self.assertEqual(dialog.result.count(),0)
        self.assertFalse(dialog.run.isEnabled())
        dialog.query.setText("pdf")
        self.assertGreater(dialog.result.count(),2)
        old=dialog.result.currentRow()
        QTest.keyClick(dialog.query,Qt.Key.Key_Down)
        self.assertEqual(dialog.result.currentRow(),old+1)
        dialog.reject()
        window.close()

    def test_recent_reopen_restores_page_and_clamps_after_file_changes(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            settings=QSettings(str(root/"settings.ini"),QSettings.Format.IniFormat)
            path=root/"sample.pdf"
            with pdf.open() as doc:
                for _ in range(4):
                    doc.new_page()
                doc.save(path)
            w=Window()
            w.recent=RecentFiles(settings)
            self.assertTrue(w.open_path(path))
            w.go(3)
            w.close_file()
            self.assertEqual(RecentFiles(settings).page(path),3)
            self.assertTrue(w.open_path(path))
            self.assertEqual(w.doc.index,3)
            w.close_file()
            with pdf.open() as doc:
                doc.new_page()
                doc.save(path)
            self.assertTrue(w.open_path(path))
            self.assertEqual(w.doc.index,0)
            w.close()
            entries=RecentFiles(settings).entries
            self.assertEqual(len(entries),1)
            self.assertEqual(set(entries[0]),{"path","page"})

    def test_create_field_by_drag_fill_save_and_reopen(self):
        window=Window()
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        window.blank()
        window.tab("Forms")
        window.select("Text field")
        QTest.qWait(100)
        def name_field():
            dialog=self.app.activeModalWidget()
            self.assertEqual(dialog.windowTitle(),"Create text field")
            dialog.findChildren(QLineEdit)[0].setText("Company")
            dialog.accept()
        QTimer.singleShot(50,name_field)
        QTest.mousePress(window.canvas,Qt.MouseButton.LeftButton,pos=QPoint(45,55))
        QTest.mouseMove(window.canvas,QPoint(175,85))
        QTest.mouseRelease(window.canvas,Qt.MouseButton.LeftButton,pos=QPoint(175,85))
        self.assertEqual([field.field_name for field in window.doc.page.widgets()],["Company"])
        def fill():
            dialog=self.app.activeModalWidget()
            dialog.findChild(QLineEdit).setText("Sample company")
            dialog.accept()
        QTimer.singleShot(50,fill)
        window.fill_fields()
        with TemporaryDirectory() as folder:
            target=Path(folder)/"form.pdf"
            window.destination=lambda _:str(target)
            self.assertTrue(window.save())
            with pdf.open(target) as saved:
                self.assertEqual(next(saved[0].widgets()).field_value,"Sample company")
        window.close()

    def test_form_rotation_and_duplicate_name_rollback(self):
        from document import Document
        from operations import create_field
        doc=pdf.open()
        for angle in (0,90,180,270):
            doc.new_page().set_rotation(angle)
        model=Document(doc)
        for index,angle in enumerate((0,90,180,270)):
            model.index=index
            model.change(lambda:create_field(model.page,pdf.Rect(45,65,225,105),"Text field",f"Field {index}"))
            page=model.page
            widget=next(page.widgets())
            shown=widget.rect*model.page.rotation_matrix
            self.assertAlmostEqual(shown.x0,45,delta=.01)
            self.assertAlmostEqual(shown.y0,65,delta=.01)
            widget.field_value="Hello"
            widget.update()
            self.assertIn("Hello",page.get_text())
            line=page.get_text("dict")["blocks"][0]["lines"][0]
            direction=pdf.Point(line["dir"])*page.rotation_matrix-pdf.Point(0,0)*page.rotation_matrix
            self.assertAlmostEqual(direction.x,1,delta=.01)
            self.assertAlmostEqual(direction.y,0,delta=.01)
        with self.assertRaises(ValueError):
            model.change(lambda:create_field(model.page,pdf.Rect(50,145,150,175),"Checkbox","Field 0"))
        self.assertEqual(len(list(model.page.widgets())),1)
        model.pdf.close()

    def test_review_comments_edit_jump_and_undo(self):
        from review import comments,ReviewDialog,update_comment
        window=Window()
        doc=pdf.open()
        first=doc.new_page()
        first.add_text_annot((55,110),"First review note")
        second=doc.new_page()
        second.add_text_annot((60,120),"Review invoice amount")
        window.start(doc,"Review.pdf")
        notes=comments(doc)
        self.assertEqual([item.page for item in notes],[0,1])
        dialog=ReviewDialog(window)
        dialog.search.setText("invoice")
        self.assertEqual(dialog.list.count(),1)
        dialog.jump()
        self.assertEqual(window.doc.index,1)
        note=notes[1]
        self.assertTrue(window.change(lambda:update_comment(window.doc.pdf,note.page,note.xref,"Reviewed")))
        self.assertEqual(comments(window.doc.pdf)[1].text,"Reviewed")
        window.travel()
        self.assertEqual(comments(window.doc.pdf)[1].text,"Review invoice amount")
        window.doc.saved=window.doc.rev
        window.close()

    def test_dropdown_fields_preserve_choices_and_filled_value(self):
        from operations import create_field
        from document import write_copy
        window=Window()
        window.blank()
        page=window.doc.page
        create_field(page,pdf.Rect(45,80,250,115),"Drop-down","Status",
                     choices=[" Pending ","Approved","Pending"])
        window.sync()
        def fill_dropdown():
            from PySide6.QtWidgets import QComboBox
            dialog=self.app.activeModalWidget()
            dialog.findChild(QComboBox).setCurrentText("Approved")
            dialog.accept()
        QTimer.singleShot(50,fill_dropdown)
        window.fill_fields()
        with TemporaryDirectory() as folder:
            path=Path(folder)/"dropdown.pdf"
            write_copy(window.doc.pdf,path)
            with pdf.open(path) as saved:
                page=saved[0]
                field=next(page.widgets())
                self.assertEqual(field.choice_values,["Pending","Approved"])
                self.assertEqual(field.field_value,"Approved")
        window.doc.saved=window.doc.rev
        window.close()

    def test_print_range_to_pdf_output(self):
        from unittest.mock import patch
        from PySide6.QtPrintSupport import QPrinter
        class PrintSelection:
            def __init__(self,printer,parent):
                self.printer=printer
            def exec(self):
                self.printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
                self.printer.setOutputFileName(str(output))
                self.printer.setPrintRange(QPrinter.PrintRange.PageRange)
                self.printer.setFromTo(2,3)
                return 1
            def setMinMax(self,*_): pass
            def setFromTo(self,*_): pass
            def setOption(self,*_): pass
            def deleteLater(self): pass
        window=Window()
        document=pdf.open()
        for index in range(3):
            document.new_page().insert_text((50,110),f"Printed page {index+1}",fontsize=26)
        window.start(document,"Print.pdf")
        with TemporaryDirectory() as folder:
            output=Path(folder)/"printed.pdf"
            def windows_print(dialog):
                dialog.use_system()
                return dialog.result()
            with patch("studio.QPrintDialog",PrintSelection),patch("printing.PrintDialog.exec",windows_print):
                window.print_pdf()
            with pdf.open(output) as printed:
                self.assertEqual(len(printed),2)
                self.assertGreater(len(printed[0].get_images()),0)
        window.close()

    def test_print_command_uses_the_print_page(self):
        from unittest.mock import patch
        from printing import TO_FILE
        window=Window()
        document=pdf.open()
        for _ in range(3):
            document.new_page()
        window.start(document,"Print.pdf")
        with TemporaryDirectory() as folder:
            output=Path(folder)/"printed.pdf"
            window.destination=lambda _:str(output)
            def choose(dialog):
                dialog.printer.setCurrentIndex(dialog.printer.findText(TO_FILE))
                dialog.which.setCurrentIndex(dialog.which.findData("custom"))
                dialog.custom.setText("2-3")
                dialog.ok.click()
                return dialog.result()
            with patch("printing.PrintDialog.exec",choose),patch.object(window,"print_system") as system:
                window.print_pdf()
            system.assert_not_called()
            with pdf.open(output) as printed:
                self.assertEqual(len(printed),2)
        window.close()

    def test_mixed_pdf_and_image_drop_keeps_input_order(self):
        from PySide6.QtCore import QMimeData,QPointF,QUrl
        from PySide6.QtGui import QImage,QDragEnterEvent,QDropEvent
        window=Window()
        with TemporaryDirectory() as folder:
            root=Path(folder)
            source=root/"original.pdf"
            image=root/"picture.png"
            with pdf.open() as doc:
                doc.new_page().insert_text((45,90),"Original first page")
                doc.save(source)
            picture=QImage(40,30,QImage.Format.Format_RGB888)
            picture.fill(Qt.GlobalColor.red)
            self.assertTrue(picture.save(str(image)))
            mime=QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(source)),QUrl.fromLocalFile(str(image))])
            drag=QDragEnterEvent(QPointF(25,25),Qt.DropAction.CopyAction,mime,
                                Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
            window.dragEnterEvent(drag)
            self.assertTrue(drag.isAccepted())
            drop=QDropEvent(QPointF(25,25),Qt.DropAction.CopyAction,mime,
                            Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
            window.dropEvent(drop)
            self.assertEqual(len(window.doc.pdf),2)
            self.assertIn("Original first page",window.doc.pdf[0].get_text())
            self.assertTrue(window.doc.pdf[1].get_images())
            window.doc.saved=window.doc.rev
        window.close()

    def test_field_properties_update_shared_canonical_field_and_widgets(self):
        from operations import change_field,field_owner
        doc=pdf.open()
        for _ in range(2):
            page=doc.new_page()
            widget=pdf.Widget()
            widget.field_name="Personal.Company"
            widget.field_type=pdf.PDF_WIDGET_TYPE_TEXT
            widget.rect=pdf.Rect(40,70,240,110)
            page.add_widget(widget)
        page=doc[0]
        widget=next(page.widgets())
        widget.field_value="Shared value"
        widget.update()
        selected=list(doc[1].widgets())[0].xref
        page=doc[1]
        change_field(page,selected,pdf.Rect(80,130,380,180),"Company label",12.5,True,"Cour")
        for index,page in enumerate(doc):
            field=next(page.widgets())
            self.assertEqual(field.field_value,"Shared value")
            self.assertEqual(field.field_label,"Company label")
            self.assertAlmostEqual(field.text_fontsize,12.5)
            self.assertTrue(field.field_flags & pdf.PDF_FIELD_IS_REQUIRED)
            self.assertEqual(field.text_font,"Cour")
            expected=pdf.Rect(40,70,240,110) if index==0 else pdf.Rect(80,130,380,180)
            self.assertEqual(field.rect,expected)
        owner=field_owner(doc,selected)
        self.assertEqual(doc.xref_get_key(owner,"TU"),("string","Company label"))
        self.assertIn("12.5 Tf",doc.xref_get_key(owner,"DA")[1])
        doc.close()

    def test_edit_field_properties_from_canvas(self):
        from operations import create_field
        from PySide6.QtWidgets import QDoubleSpinBox
        window=Window()
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        window.blank()
        create_field(window.doc.page,pdf.Rect(50,80,250,125),"Text field","Name")
        window.sync()
        window.tab("Forms")
        window.select("Edit field")
        QTest.qWait(100)
        def edit():
            dialog=self.app.activeModalWidget()
            self.assertEqual(dialog.windowTitle(),"Field properties")
            controls=dialog.findChildren(QDoubleSpinBox)
            controls[0].setValue(85)
            controls[1].setValue(140)
            dialog.accept()
        QTimer.singleShot(50,edit)
        point=QPoint(round(100*window.canvas.scale),round(100*window.canvas.scale))
        QTest.mouseClick(window.canvas,Qt.MouseButton.LeftButton,pos=point)
        field=next(window.doc.page.widgets())
        self.assertAlmostEqual(field.rect.x0,85)
        self.assertAlmostEqual(field.rect.y0,140)
        window.travel()
        self.assertEqual(next(window.doc.page.widgets()).rect,pdf.Rect(50,80,250,125))
        window.doc.saved=window.doc.rev
        window.close()

    def test_page_setup_creates_landscape_colored_grid_from_dialog(self):
        from PySide6.QtWidgets import QComboBox,QSpinBox
        from widgets import Swatch
        window=Window()
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        def choose():
            dialog=self.app.activeModalWidget()
            self.assertEqual(dialog.windowTitle(),"New document")
            combos=dialog.findChildren(QComboBox)
            combos[0].setCurrentText("Letter")
            combos[1].setCurrentText("Landscape")
            combos[2].setCurrentText("Grid")
            dialog.findChild(QSpinBox).setValue(3)
            dialog.findChild(Swatch).set_color("#fff2dd")
            dialog.accept()
        QTimer.singleShot(50,choose)
        window.create_document()
        self.assertEqual(len(window.doc.pdf),3)
        page=window.doc.page
        self.assertEqual(page.rect,pdf.Rect(0,0,792,612))
        drawings=page.get_drawings()
        self.assertEqual(drawings[0]["type"],"f")
        self.assertEqual(drawings[-1]["type"],"s")
        self.assertGreater(len(drawings[-1]["items"]),20)
        self.assertTrue(window.doc.dirty)
        window.doc.saved=window.doc.rev
        window.close()

    def test_page_setup_cancellation_preserves_open_document(self):
        window=Window()
        window.blank()
        original=window.doc
        QTimer.singleShot(50,lambda:self.app.activeModalWidget().reject())
        window.create_document()
        self.assertIs(window.doc,original)
        self.assertEqual(len(window.doc.pdf),1)
        window.doc.saved=window.doc.rev
        window.close()

    def test_file_menu_exposes_page_setup(self):
        window=Window()
        window.file_menu()
        names=[b.text().strip() for b in window.file_page.entries]
        self.assertIn("Page setup",names)
        window.close()

    def test_flatten_form_copy_preserves_working_fields_and_visual_output(self):
        from operations import create_field
        window=Window()
        window.blank()
        page=window.doc.page
        xref=create_field(page,pdf.Rect(40,80,260,120),"Text field","Company")
        field=page.load_widget(xref)
        field.field_value="Example company"
        field.update()
        page.add_text_annot((400,400),"Keep this note")
        before=page.get_pixmap().samples
        dirty=window.doc.dirty
        with TemporaryDirectory() as folder:
            output=Path(folder)/"completed.pdf"
            window.destination=lambda _:str(output)
            QTimer.singleShot(50,lambda:self.app.activeModalWidget().accept())
            window.flatten_form_copy()
            with pdf.open(output) as saved:
                self.assertFalse(saved.is_form_pdf)
                self.assertEqual(list(saved[0].widgets()),[])
                self.assertIn("Example company",saved[0].get_text())
                self.assertEqual(before,saved[0].get_pixmap().samples)
                self.assertEqual(len(list(saved[0].annots())),1)
        self.assertEqual(next(window.doc.page.widgets()).field_value,"Example company")
        self.assertEqual(window.doc.dirty,dirty)
        self.assertEqual(str(window.path),"Untitled.pdf")
        window.doc.saved=window.doc.rev
        window.close()

    def test_flattened_copy_keeps_current_pdf_password(self):
        from operations import create_field,flatten_forms
        from document import Document
        document=pdf.open()
        page=document.new_page()
        create_field(page,pdf.Rect(40,60,240,100),"Checkbox","Approved")
        model=Document(document,password="known-test-password")
        with TemporaryDirectory() as folder:
            output=Path(folder)/"private-completed.pdf"
            before=document.tobytes(no_new_id=True)
            flatten_forms(model,output)
            self.assertTrue(document.tobytes(no_new_id=True)==before, "Flatten changed the source")
            with pdf.open(output) as saved:
                self.assertTrue(saved.needs_pass)
                self.assertTrue(saved.authenticate("known-test-password"))
                self.assertFalse(saved.is_form_pdf)
        document.close()

    def test_help_is_scrollable_and_identifies_running_version(self):
        from main import VERSION
        from PySide6.QtWidgets import QTextBrowser
        window=Window()
        seen={}
        def inspect():
            dialog=self.app.activeModalWidget()
            try:
                browser=dialog.findChild(QTextBrowser)
                seen["text"]=browser.toPlainText()
                seen["scroll"]=browser.verticalScrollBar().maximum()
                seen["height"]=dialog.height()
            finally:
                dialog.reject()
        QTimer.singleShot(100,inspect)
        window.help()
        self.assertIn(VERSION,seen["text"])
        self.assertIn("Flatten copy",seen["text"])
        self.assertIn("multi-page TIFF",seen["text"])
        self.assertGreater(seen["scroll"],0)
        self.assertLessEqual(seen["height"],560)
        self.assertIn(VERSION,window.windowTitle())
        window.close()

    def test_recent_same_filename_in_different_folders_survives_eviction(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            ini = str(root/"isolated.ini")
            def reload_recent():
                return RecentFiles(QSettings(ini, QSettings.Format.IniFormat))

            with pdf.open() as doc:
                for _ in range(4):
                    doc.new_page()
                sample = doc.tobytes()
            paths = [root/f"भाग {i}"/"Invoice.pdf" for i in range(13)]
            recent = reload_recent()
            for path in paths:
                path.parent.mkdir()
                path.write_bytes(sample)
            for path in paths[:12]:
                recent.record(path, 1)
            # Reopening the oldest entry should protect it from eviction.
            recent.record(paths[0].with_name("INVOICE.PDF"), 3)
            recent.record(paths[12], 2)
            recent = reload_recent()
            self.assertEqual(len(recent.entries), 12)
            self.assertEqual([recent.page(path) for path in paths], [3, 0]+[1]*10+[2])
            self.assertEqual(Path(recent.entries[0]["path"]), paths[12].resolve())
            recent.forget(paths[0])
            recent = reload_recent()
            self.assertEqual(len(recent.entries), 11)
            self.assertEqual(recent.page(paths[0]), 0)
            self.assertEqual(recent.page(paths[12]), 2)
            recent.clear()
            self.assertEqual(reload_recent().entries, [])
            for path in paths:
                self.assertEqual(path.read_bytes(), sample)

    def test_invalid_recent_settings(self):
        with TemporaryDirectory() as folder:
            settings=QSettings(str(Path(folder)/"settings.ini"),QSettings.Format.IniFormat)
            for data in ["invalid json","null","{}",'[{"path":false,"page":1}]']:
                settings.setValue("recentDocuments",data)
                store=RecentFiles(settings)
                self.assertEqual(store.entries,[])


if __name__=="__main__":
    unittest.main(verbosity=2)

