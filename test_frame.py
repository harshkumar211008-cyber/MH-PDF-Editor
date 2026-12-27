"""The window frame: colours, ribbon, File page, side panel, status bar and start page."""
import unittest

from PySide6.QtTest import QTest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractButton, QApplication, QMessageBox

import pymupdf as pdf

import canvas
import frame

from PySide6.QtGui import QColor

import theme
import widgets
from main import Window
from test_easy import EasyTests


class PaletteTests(unittest.TestCase):
    def tearDown(self):
        theme.mode = "light"

    def test_palette(self):
        for old in ("#0b775c", "#00805f", "#d8efe7", "#f2f8f6"):
            self.assertNotIn(old, widgets.STYLE.lower())
        self.assertEqual(theme.RED, "#c62828")
        self.assertIn(theme.RED, widgets.STYLE)
        theme.mode = "dark"
        red = QColor(theme.color(theme.RED))
        self.assertGreater(red.lightnessF(), .6)
        self.assertGreater(red.red(), red.green()+60)
        self.assertLess(QColor(theme.color("#ffffff")).lightness(), QColor("#303030").lightness())


OLD_COMMANDS = {"Flatten copy", "Fix marks", "Excel tables", "Comments", "Fill form", "Fill from a list", "QR code", "Find fields",
                "Organize", "Insert", "Scan photos", "Extract", "Split", "Rotate", "Straighten", "Page size", "Header and footer",
                "Number pages", "Watermark", "Private details", "Bookmarks", "Recognize text", "Compress", "Archive copy",
                "Properties", "Protect PDF", "Remove password", "Convert", "Many files", "Certificate", "Verify signatures", "Compare"}


class FrameTests(EasyTests):
    def visible(self, key):
        return [b for b in self.w.ribbon_bar.buttons(key) if b.isVisible()]

    def test_every_tool_has_a_button(self):
        keys = {key for groups in frame.RIBBON.values() for _, large, small in groups for key in large+small}
        self.assertFalse((set(canvas.TOOLS) | OLD_COMMANDS) - keys)
        self.assertEqual(list(frame.RIBBON), ["Home", "Edit", "Comment", "Pages", "Convert", "Protect", "Forms"])
        for key in keys:
            self.assertIn(key, {**self.w.tools, **self.w.commands})
        # Every tool can also be found with Find a tool, under a tab other than Home.
        found = {name for names in self.w.groups.values() for name in names}
        self.assertFalse((set(canvas.TOOLS) - {"Hand"} | OLD_COMMANDS) - found)
        self.assertNotIn("Home", self.w.groups)

    def test_tool_on_two_tabs(self):
        self.open()
        self.w.select("Edit")
        buttons = self.w.ribbon_bar.buttons("Edit")
        self.assertGreaterEqual(len(buttons), 2)
        self.assertTrue(all(b.isChecked() for b in buttons))
        self.w.tab("Edit")
        self.assertEqual(self.w.canvas.tool, "Edit")
        self.assertTrue(self.visible("Edit")[0].isChecked())
        self.w.select("Hand")
        self.assertFalse(any(b.isChecked() for b in buttons))

    def test_tabs_switch_pages(self):
        self.open()
        self.assertTrue(self.w.tabs["Home"].isChecked())
        self.w.tab("Comment")
        self.assertTrue(self.w.tabs["Comment"].isChecked())
        self.assertFalse(self.w.tabs["Home"].isChecked())
        self.assertEqual(self.w.group, "Comment")
        self.assertTrue(self.visible("Underline"))
        self.assertFalse(self.visible("Organize"))
        self.w.tabs["Pages"].click()
        self.assertTrue(self.visible("Organize"))

    def test_fold(self):
        self.open()
        self.w.ribbon_bar.fold(True)
        self.assertFalse(self.visible("Edit"))
        self.w.tabs["Protect"].click()
        self.assertTrue(self.visible("Redact"))
        self.assertEqual(self.w.group, "Protect")

    def test_narrow_window(self):
        self.open()
        for width in (885, 1240):
            self.w.resize(width, 640)
            QTest.qWait(30)
            for name in frame.RIBBON:
                self.w.tab(name)
                QApplication.processEvents()
                view = self.w.ribbon_bar.scroll.viewport()
                for key in {k for _, large, small in frame.RIBBON[name] for k in large+small}:
                    for b in self.visible(key):
                        right = b.mapTo(view, b.rect().topRight()).x()
                        self.assertLessEqual(right, view.width(), (width, name, key))
                        self.assertGreater(b.width(), 20, (width, name, key))

    def test_file_page(self):
        path = self.open(pages=3)
        self.w.recent.entries = [dict(path=str(path), page=0)]
        self.w.go(1)
        self.w.zoom(1.5)
        scale = self.w.canvas.scale
        self.w.ribbon_bar.file.click()
        self.assertIs(self.w.stack.currentWidget(), self.w.file_page)
        names = [b.text().strip() for b in self.w.file_page.entries]
        for name in ("New PDF", "Page setup", "Open", "Save", "Save as", "Print", "Close file", "Dark mode", "Help"):
            self.assertIn(name, names)
        self.assertEqual(self.w.file_page.recent.count(), 1)
        QTest.keyClick(self.w.file_page, Qt.Key.Key_Escape)
        self.assertIs(self.w.stack.currentWidget(), self.w.editor)
        self.assertEqual(self.w.doc.index, 1)
        self.assertAlmostEqual(self.w.canvas.scale, scale)
        # Close from the File page still asks about unsaved changes.
        self.w.change(lambda: self.w.doc.page.insert_text((60, 300), "Changed", fontsize=12))
        self.w.show_file_page()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel) as asked:
            self.w.file_page.button("Close file").click()
        asked.assert_called_once()
        self.assertEqual(len(self.w.sessions), 1)
        self.assertIs(self.w.stack.currentWidget(), self.w.editor)

    def test_file_page_without_file(self):
        self.w.file_menu()
        self.assertIs(self.w.stack.currentWidget(), self.w.file_page)
        self.assertFalse(self.w.file_page.button("Save").isEnabled())
        self.assertTrue(self.w.file_page.button("New PDF").isEnabled())
        self.w.file_page.button("New PDF").click()
        self.assertEqual(len(self.w.sessions), 1)
        self.assertIs(self.w.stack.currentWidget(), self.w.editor)

    def test_advanced_search_scopes_navigation_and_privacy(self):
        from advanced_search import AdvancedSearch
        path = self.root/"search.pdf"
        with pdf.open() as doc:
            doc.new_page().insert_text((60,80), "Review invoice")
            page = doc.new_page()
            page.insert_text((60,80), "reviewer")
            page.add_text_annot((110,130), "Review comment")
            for n, value in enumerate(("Review field", "Review secret")):
                field = pdf.Widget()
                field.field_type = pdf.PDF_WIDGET_TYPE_TEXT
                field.field_name = f"answer{n}"
                field.field_value = value
                field.field_flags = pdf.PDF_TX_FIELD_IS_PASSWORD if n else 0
                field.rect = pdf.Rect(40,200+n*60,250,240+n*60)
                page.add_widget(field)
            page.set_rotation(90)
            doc.set_toc([[1,"Review section",2]])
            doc.save(path)
        original = path.read_bytes()
        self.assertTrue(self.w.open_path(path))
        def choose(dialog):
            def rows():
                for _ in range(150):
                    if not dialog.timer.isActive():
                        break
                    QTest.qWait(10)
                self.assertFalse(dialog.timer.isActive())
                return [dialog.results.item(i).text() for i in range(dialog.results.count())]
            dialog.show()
            dialog.query.setText("review")
            self.assertEqual(len(rows()), 5)
            dialog.options["Whole words"].click()
            self.assertEqual(len(rows()), 4)
            dialog.options["Match case"].click()
            self.assertEqual(rows(), [])
            dialog.query.setText("secret")
            self.assertEqual(rows(), [])
            dialog.query.setText("Review")
            for name in ("Page text","Bookmarks","Form values"):
                dialog.options[name].click()
            hits = rows()
            self.assertEqual(len(hits),1)
            self.assertIn("Review comment",hits[0])
            dialog.open_button.click()
            return dialog.result()
        with patch.object(AdvancedSearch, "exec", choose):
            self.w.show_find()
            self.w.find.advanced.click()
        self.assertEqual(self.w.doc.index, 1)
        self.assertFalse(self.w.doc.dirty)
        self.assertEqual(path.read_bytes(), original)

    def test_advanced_search_resets_and_limits_results(self):
        from advanced_search import AdvancedSearch
        self.open(pages=4)
        dialog = AdvancedSearch(self.w, "Invoice")
        try:
            dialog.limit = 2
            for _ in range(100):
                if not dialog.timer.isActive():
                    break
                QTest.qWait(10)
            self.assertEqual(dialog.results.count(), 2)
            self.assertIn("first 2", dialog.status.text())
            dialog.query.setText("Second")
            self.assertEqual(dialog.results.count(), 0)
            self.assertFalse(dialog.open_button.isEnabled())
            dialog.reject()
            self.assertFalse(dialog.timer.isActive())
        finally:
            dialog.deleteLater()

    def test_advanced_search_only_selected_form_choices(self):
        from advanced_search import AdvancedSearch
        path = self.root/"choices.pdf"
        with pdf.open() as doc:
            page = doc.new_page()
            for i,kind in enumerate((pdf.PDF_WIDGET_TYPE_COMBOBOX, pdf.PDF_WIDGET_TYPE_LISTBOX)):
                field = pdf.Widget()
                field.field_name = f"choice{i}"
                field.field_type = kind
                field.choice_values = ["Pending", "Approved", "Declined"]
                field.field_value = "Approved"
                field.rect = pdf.Rect(45, 80+i*120, 250, 165+i*120)
                page.add_widget(field)
            page.set_rotation(270)
            doc.save(path)
        self.assertTrue(self.w.open_path(path))
        dialog = AdvancedSearch(self.w)
        try:
            def results(query):
                dialog.query.setText(query)
                for _ in range(100):
                    if not dialog.timer.isActive():
                        break
                    QTest.qWait(15)
                self.assertFalse(dialog.timer.isActive())
                return [dialog.results.item(i) for i in range(dialog.results.count())]
            self.assertEqual(results("Pending"), [])
            matches = results("Approved")
            self.assertEqual(len(matches), 2)
            page = self.w.doc.pdf[0]
            self.assertEqual([item.data(Qt.ItemDataRole.UserRole)[1] for item in matches],
                             [w.rect * page.rotation_matrix for w in page.widgets()])
            dialog.options["Form values"].click()
            self.assertEqual(results("Approved"), [])
            self.assertFalse(self.w.doc.dirty)
        finally:
            dialog.reject()
            dialog.deleteLater()

    def test_multi_search_results_and_navigation(self):
        from advanced_search import AdvancedSearch
        current = self.open("draft.pdf", pages=1, text="Not selected")
        self.assertTrue(self.w.change(lambda: self.w.doc.page.insert_text((45,180),"Orchid draft")))
        a = self.make("report.pdf",pages=1,text="Orchid quote")
        (self.root/"other").mkdir()
        b = self.root/"other"/"report.pdf"
        with pdf.open() as doc:
            doc.new_page().insert_text((60,90),"Orchids")
            page = doc.new_page()
            page.set_rotation(90)
            page.add_text_annot((50,80),"Orchid delivery")
            doc.set_toc([[1,"Orchid approval",2]])
            doc.save(b)
        paths = [a,b,current]
        before = [p.read_bytes() for p in paths]
        def choose(d):
            d.set_files(paths+[a])
            d.options["Whole words"].setChecked(True)
            d.query.setText("Orchid")
            self.wait_search(d)
            self.assertEqual(d.results.count(),4)
            items = [d.results.item(i) for i in range(4)]
            self.assertIn("other",items[1].toolTip())
            self.assertIn("draft",items[-1].text())
            self.assertEqual(len(self.w.sessions),1)
            d.results.setCurrentRow(next(i for i,x in enumerate(items) if "delivery" in x.text()))
            d.open_result()
            return d.result()
        with patch.object(AdvancedSearch,"exec",choose):
            self.w.advanced_search()
        self.assertEqual(self.w.path,b.resolve())
        self.assertEqual(self.w.doc.index,1)
        self.assertEqual(len(self.w.sessions),2)
        self.w.files.setCurrentIndex(0)
        self.assertTrue(self.w.doc.dirty)
        self.w.undo.click()
        self.assertNotIn("Orchid",self.w.doc.page.get_text())
        self.w.redo.click()
        self.assertIn("Orchid",self.w.doc.page.get_text())
        self.assertEqual([p.read_bytes() for p in paths],before)

    def wait_search(self,d):
        for _ in range(500):
            if not d.timer.isActive():
                break
            QTest.qWait(10)
        self.assertFalse(d.timer.isActive(),d.status.text())

    def test_multi_search_bad_files_and_no_open_tab(self):
        from advanced_search import AdvancedSearch
        bad = self.root/"damaged.pdf"
        bad.write_bytes(b"invalid")
        locked = self.root/"locked.pdf"
        with pdf.open() as doc:
            doc.new_page().insert_text((60,90),"Orchid private")
            doc.save(locked,encryption=pdf.PDF_ENCRYPT_AES_256,user_pw="fixture",owner_pw="owner")
        good = self.make("good.pdf", pages=1, text="Orchid")
        d = AdvancedSearch(self.w)
        try:
            with patch("advanced_search.QFileDialog.getOpenFileNames",
                       return_value=([str(p) for p in [bad,locked,self.root/"missing.pdf",good]],"")):
                d.choose_button.click()
            d.query.setText("Orchid")
            self.wait_search(d)
            self.assertEqual(d.results.count(),1)
            self.assertIn("good.pdf",d.results.item(0).text())
            self.assertIn("3",d.issue_button.text())
            self.assertIn("locked.pdf",d.issue_button.toolTip())
            self.assertFalse(self.w.sessions)
            d.query.setText("no such phrase")
            self.wait_search(d)
            self.assertEqual(d.results.count(),0)
            self.assertFalse(d.open_button.isEnabled())
        finally:
            d.reject()
            d.deleteLater()

    def test_multi_search_cancel_releases_files_and_reset(self):
        from advanced_search import AdvancedSearch
        self.open("current.pdf",pages=1,text="Current")
        other = self.make("large.pdf",pages=128,text="Orchid")
        d = AdvancedSearch(self.w,"Orchid")
        try:
            d.set_files([other])
            for _ in range(100):
                if d.results.count():
                    break
                QTest.qWait(10)
            self.assertGreater(d.results.count(),0)
            d.stop_button.click()
            self.assertFalse(d.timer.isActive())
            self.assertIn("Stopped",d.status.text())
            other.rename(self.root/"closed.pdf")
            d.current_button.click()
            d.query.setText("Current")
            self.wait_search(d)
            self.assertEqual(d.results.count(),1)
            self.assertNotIn("large.pdf",d.results.item(0).text())
        finally:
            d.reject()
            d.deleteLater()

    def test_multi_search_shortcut_and_changed_result(self):
        from advanced_search import AdvancedSearch
        path = self.make("changing.pdf", pages=1, text="Orchid")
        handled = []
        def exercise(d):
            handled.append(d.status.text())
            d.set_files([path])
            d.query.setText("Orchid")
            self.wait_search(d)
            self.assertEqual(d.results.count(),1)
            with patch("advanced_search.QFileDialog.getOpenFileNames",return_value=([], "")):
                d.choose_button.click()
            self.assertEqual(d.results.count(),1)
            path.write_bytes(path.read_bytes()+b"\n")
            d.open_result()
            self.assertIn("changed",d.status.text())
            self.assertFalse(d.result())
            d.query.setText("orchid")
            self.wait_search(d)
            d.open_result()
            return d.result()
        key = next(k for k in self.w.findChildren(QShortcut) if k.key()==QKeySequence("Ctrl+Shift+F"))
        with patch.object(AdvancedSearch,"exec",exercise):
            key.activated.emit()
        self.assertEqual(handled,["Choose PDFs to start a search."])
        self.assertEqual(self.w.path,path.resolve())

    def test_multi_search_unlocked_tab_and_closed_protected_file(self):
        from advanced_search import AdvancedSearch
        paths = [self.root/"opened.pdf", self.root/"closed.pdf"]
        for path in paths:
            with pdf.open() as doc:
                doc.new_page().insert_text((60,90),"Orchid "+path.stem)
                doc.save(path,encryption=pdf.PDF_ENCRYPT_AES_256,user_pw="sample",owner_pw="owner")
        originals = [path.read_bytes() for path in paths]
        with patch("main.QInputDialog.getText",return_value=("sample",True)) as prompt:
            self.assertTrue(self.w.open_path(paths[0]))
            prompt.assert_called_once()
            d = AdvancedSearch(self.w,"Orchid")
            try:
                d.set_files(paths[::-1])
                self.wait_search(d)
                self.assertEqual(d.results.count(),1)
                self.assertIn("Orchid opened",d.results.item(0).text())
                self.assertEqual(len(d.issues),1)
                self.assertIn("closed.pdf",d.issues[0])
                prompt.assert_called_once()
            finally:
                d.reject()
                d.deleteLater()
        self.assertFalse(self.w.doc.pdf.is_closed)
        self.assertFalse(self.w.doc.dirty)
        self.assertEqual([p.read_bytes() for p in paths],originals)

    def test_multi_search_reselect_during_scan(self):
        from advanced_search import AdvancedSearch
        first = self.make("previous.pdf",pages=8,text="Orchid previous")
        last = self.make("new.pdf",pages=1,text="Orchid replacement")
        d = AdvancedSearch(self.w,"Orchid")
        try:
            d.set_files([self.root/"missing.pdf",first])
            # Advance past the missing file and exactly one page before reselecting.
            for _ in range(2):
                d.timer.stop()
                d.step()
            self.assertTrue(d.timer.isActive())
            self.assertEqual(len(d.issues),1)
            self.assertEqual(d.results.count(),1)
            previous = d.owned
            d.set_files([last])
            self.assertTrue(previous.is_closed)
            self.assertEqual(d.issues,[])
            self.assertTrue(d.issue_button.isHidden())
            self.assertFalse(d.open_button.isEnabled())
            self.assertEqual(d.results.count(),0)
            self.wait_search(d)
            self.assertEqual(d.results.count(),1)
            self.assertIn("Orchid replacement",d.results.item(0).text())
            d.open_result()
            self.assertEqual(d.target_path,last.absolute())
        finally:
            d.reject()
            d.deleteLater()

    def test_multi_search_global_limit_and_narrowing(self):
        from advanced_search import AdvancedSearch
        paths = [self.root/"first.pdf", self.root/"second.pdf"]
        for i,path in enumerate(paths):
            with pdf.open() as doc:
                doc.new_page()
                doc.set_toc([[1, f"Record {i}-{n:04d}", 1] for n in range(1001)])
                doc.save(path)
        d = AdvancedSearch(self.w,"Record")
        try:
            d.set_files(paths)
            self.wait_search(d)
            self.assertEqual(d.results.count(),2000)
            self.assertIn("first 2000",d.status.text())
            self.assertIn("Record 0-1000",d.results.item(1000).text())
            self.assertIn("Record 1-0998",d.results.item(1999).text())
            self.assertIsNone(d.owned)
            self.assertFalse(d.stop_button.isEnabled())
            d.query.setText("Record 1-1000")
            self.wait_search(d)
            self.assertEqual(d.results.count(),1)
            self.assertFalse(d.issues)
            d.open_result()
            self.assertEqual(d.target_path,paths[1].absolute())
            self.assertEqual(d.target,(0,None))
        finally:
            d.reject()
            d.deleteLater()

    def test_multi_search_recovers_from_page_extraction_error(self):
        from advanced_search import AdvancedSearch, sources
        first = self.make("partial.pdf", pages=3, text="Orchid shipment")
        second = self.make("later.pdf", pages=1, text="Orchid receipt")

        def read_page(page, selected, bookmarks):
            if page.number == 1:
                raise RuntimeError("Simulated text extraction failure")
            yield from sources(page, selected, bookmarks)

        d = AdvancedSearch(self.w, "Orchid")
        try:
            with patch("advanced_search.sources", read_page):
                d.set_files([first, second])
                self.wait_search(d)
            self.assertEqual(len(d.issues), 1)
            self.assertIn("partial.pdf", d.issues[0])
            self.assertIn("Page 2", d.issues[0])
            self.assertIn("Simulated text extraction failure", d.issues[0])
            self.assertFalse(d.issue_button.isHidden())
            self.assertEqual(d.results.count(), 3)
            for i, expected in enumerate(("Orchid shipment 1", "Orchid shipment 3", "Orchid receipt 1")):
                self.assertIn(expected, d.results.item(i).text())
            self.assertIsNone(d.owned)
            d.query.setText("shipment")
            self.wait_search(d)
            self.assertFalse(d.issues)
            self.assertEqual(d.results.count(), 3)
            self.assertIn("Orchid shipment 2", d.results.item(1).text())
        finally:
            d.reject()
            d.deleteLater()

    def test_multi_search_moved_file_keeps_other_results_usable(self):
        from advanced_search import AdvancedSearch
        moved = self.make("first.pdf",pages=1,text="Orchid invoice")
        stable = self.make("second.pdf",pages=2,text="Orchid summary")
        def choose(d):
            d.set_files([moved,stable])
            d.query.setText("Orchid")
            self.wait_search(d)
            self.assertEqual(d.results.count(),3)
            moved.rename(self.root/"relocated.pdf")
            d.results.setCurrentRow(0)
            d.open_result()
            self.assertFalse(d.result())
            self.assertIn("no longer available",d.status.text())
            self.assertFalse(self.w.sessions)
            d.results.setCurrentRow(2)
            d.open_result()
            return d.result()
        with patch.object(AdvancedSearch,"exec",choose):
            self.w.advanced_search()
        self.assertEqual(len(self.w.sessions),1)
        self.assertEqual(self.w.path,stable.resolve())
        self.assertEqual(self.w.doc.index,1)
        self.assertFalse(self.w.doc.dirty)

    def test_multi_search_respects_unsaved_redaction_undo_and_redo(self):
        from advanced_search import AdvancedSearch
        current = self.open("draft.pdf", pages=1, text="Orchid confidential")
        other = self.make("second.pdf", pages=1, text="Orchid public")
        before = current.read_bytes()
        def matches():
            d = AdvancedSearch(self.w, "Orchid")
            try:
                d.set_files([current, other])
                self.wait_search(d)
                self.assertFalse(d.issues)
                return [d.results.item(i).text() for i in range(d.results.count())]
            finally:
                d.reject()
                d.deleteLater()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.w.extra_area("Redact", pdf.Rect(45,75,340,108), None, 1)
        self.assertTrue(self.w.doc.dirty)
        remaining, = matches()
        self.assertIn("Orchid public", remaining)
        self.w.undo.click()
        restored, unchanged = matches()
        self.assertIn("Orchid confidential", restored)
        self.assertEqual(unchanged, remaining)
        self.w.redo.click()
        self.assertEqual(matches(), [remaining])
        self.assertTrue(self.w.doc.dirty)
        self.assertEqual(current.read_bytes(), before)

    def test_multi_search_enter_earlier_result_during_next_file(self):
        from advanced_search import AdvancedSearch
        first = self.make("first.pdf", pages=2, text="Orchid invoice")
        second = self.make("other.pdf", pages=5, text="Orchid receipt")
        def choose(d):
            d.set_files([first,second])
            d.query.setText("Orchid")
            # Advance to page one of the second file without a timing race.
            for _ in range(3):
                d.timer.stop()
                d.step()
            self.assertEqual(d.results.count(),3)
            self.assertTrue(d.timer.isActive())
            scanning = d.owned
            self.assertFalse(scanning.is_closed)
            d.results.setCurrentRow(1)
            QTest.keyClick(d.query, Qt.Key.Key_Return)
            self.assertTrue(d.result())
            self.assertTrue(scanning.is_closed)
            self.assertFalse(d.timer.isActive())
            return d.result()
        with patch.object(AdvancedSearch,"exec",choose):
            self.w.advanced_search()
        self.assertEqual(len(self.w.sessions),1)
        self.assertEqual(self.w.path,first.resolve())
        self.assertEqual(self.w.doc.index,1)
        self.assertFalse(self.w.doc.dirty)

    def test_multi_search_display_boxes_after_crop_and_rotation(self):
        from advanced_search import AdvancedSearch
        paths, expected = [], []
        for turn in (0,90,180,270):
            path = self.root/f"turn-{turn}.pdf"
            with pdf.open() as doc:
                page = doc.new_page(width=520,height=720)
                page.insert_text((110,190),"Orchid",fontsize=16)
                original, = page.search_for("Orchid")
                page.set_cropbox(pdf.Rect(40,70,480,590))
                page.set_rotation(turn)
                expected.append((original+(-40,-70,-40,-70))*page.rotation_matrix)
                doc.save(path)
            paths.append(path)
        d = AdvancedSearch(self.w,"Orchid")
        try:
            d.set_files(paths)
            self.wait_search(d)
            self.assertFalse(d.issues)
            self.assertEqual(d.results.count(),4)
            for i,rect in enumerate(expected):
                item = d.results.item(i)
                number, box = item.data(Qt.ItemDataRole.UserRole)
                self.assertEqual(number,0)
                self.assertIn(paths[i].name,item.text())
                for actual,wanted in zip(box,rect):
                    self.assertAlmostEqual(actual,wanted,delta=0.1)
        finally:
            d.reject()
            d.deleteLater()

    def test_multi_search_literal_codes_in_unicode_paths(self):
        from advanced_search import AdvancedSearch
        folder = self.root/"नमूना & QA"
        folder.mkdir()
        match = self.make("नमूना & QA/रसीद [01].pdf", pages=1, text="Invoice AB+12.30")
        decoy = self.make("other.pdf", pages=1, text="Invoice ABB12X30")
        def choose(d):
            d.set_files([decoy,match])
            d.options["Whole words"].setChecked(True)
            d.query.setText("invoice   AB+12.30")
            self.wait_search(d)
            self.assertFalse(d.issues)
            self.assertEqual(d.results.count(),1)
            self.assertIn(match.name,d.results.item(0).text())
            self.assertIn("&amp;",d.results.item(0).toolTip())
            d.options["Match case"].setChecked(True)
            self.wait_search(d)
            self.assertEqual(d.results.count(),0)
            d.query.setText("Invoice AB+12.30")
            self.wait_search(d)
            self.assertEqual(d.results.count(),1)
            d.open_result()
            return d.result()
        with patch.object(AdvancedSearch,"exec",choose):
            self.w.advanced_search()
        self.assertEqual(self.w.path,match.resolve())
        self.assertFalse(self.w.doc.dirty)

    def test_multi_search_save_as_keeps_original_and_draft_distinct(self):
        from advanced_search import AdvancedSearch
        source = self.open("source.pdf", pages=1, text="Original")
        before = source.read_bytes()
        copy = self.root/"copy.pdf"
        self.assertTrue(self.w.change(lambda: self.w.doc.page.insert_text((55,200),"SavedMarker")))
        with patch.object(self.w,"destination",return_value=str(copy)):
            self.assertTrue(self.w.save_as())
        saved = copy.read_bytes()
        self.assertTrue(self.w.change(lambda: self.w.doc.page.insert_text((55,300),"DraftMarker")))
        def choose(d):
            d.set_files([source,copy])
            d.query.setText("Marker")
            self.wait_search(d)
            self.assertEqual(d.results.count(),2)
            for i in range(2):
                self.assertIn("copy.pdf",d.results.item(i).text())
            d.query.setText("Original")
            self.wait_search(d)
            self.assertEqual(d.results.count(),2)
            d.results.setCurrentRow(0)
            d.open_result()
            return d.result()
        with patch.object(AdvancedSearch,"exec",choose):
            self.w.advanced_search()
        self.assertEqual(self.w.path,source.resolve())
        self.assertNotIn("Marker",self.w.doc.page.get_text())
        self.assertEqual(len(self.w.sessions),2)
        self.w.files.setCurrentIndex(0)
        self.assertEqual(self.w.path,copy.resolve())
        self.assertTrue(self.w.doc.dirty)
        self.assertIn("DraftMarker",self.w.doc.page.get_text())
        self.assertEqual((source.read_bytes(),copy.read_bytes()),(before,saved))

    def test_find_field(self):
        self.open(pages=2)
        self.assertTrue(self.w.search_box.isVisible())
        QTest.keyClicks(self.w.search_box, "Second")
        QTest.keyClick(self.w.search_box, Qt.Key.Key_Return)
        self.assertTrue(self.w.find.isVisible())
        self.assertEqual(self.w.find.query.text(), "Second")
        for _ in range(100):
            if "of 2" in self.w.find.counter.text():
                break
            QTest.qWait(30)
        self.assertIn("of 2", self.w.find.counter.text())
        self.assertEqual(self.w.search_box.text(), "")

    def test_top_bar(self):
        self.assertFalse(self.w.search_box.isVisible())
        self.open()
        for tip in ("Print", "Dark mode", "Undo", "Redo"):
            self.assertTrue(any(b.toolTip().startswith(tip) and b.isVisible() for b in self.w.findChildren(QAbstractButton)), tip)

    def test_bookmarks_tab(self):
        path = self.make(pages=3)
        with pdf.open(path) as doc:
            doc.set_toc([[1, "Start", 1], [1, "Last part", 3]])
            doc.saveIncr()
        self.assertTrue(self.w.open_path(path))
        self.w.side_tabs["Bookmarks"].click()
        tree = self.w.bookmark_list
        self.assertTrue(tree.isVisible())
        self.assertEqual(tree.topLevelItemCount(), 2)
        tree.itemClicked.emit(tree.topLevelItem(1), 0)
        self.assertEqual(self.w.doc.index, 2)
        self.w.side_tabs["Pages"].click()
        self.assertTrue(self.w.pages.isVisible())

    def test_no_bookmarks(self):
        self.open(pages=2)
        self.w.side_tabs["Bookmarks"].click()
        self.assertFalse(self.w.bookmark_list.isVisible())
        self.assertTrue(self.w.no_bookmarks.isVisible())
        self.assertIn("no bookmarks", self.w.no_bookmarks.text())

    def test_zoom_slider(self):
        self.open()
        self.w.slider.setValue(self.w.slider_value(200))
        QTest.qWait(30)
        self.assertEqual(self.w.percent.text(), "200%")
        self.w.zoom(1, reset=True)
        self.assertEqual(self.w.percent.text(), "100%")
        self.assertEqual(self.w.slider.value(), self.w.slider_value(100))
        self.w.fit_to("width")
        self.assertAlmostEqual(self.w.slider.value(), self.w.slider_value(int(self.w.percent.text()[:-1])), delta=1)

    def test_start_page(self):
        hero = self.w.home.hero
        names = {b.text().strip(): b for b in hero.findChildren(QAbstractButton)}
        self.assertIn("Choose a file", names)
        self.assertIn("New PDF", names)
        names["New PDF"].click()
        self.assertEqual(len(self.w.sessions), 1)
        self.w.show_home()
        with patch("main.QFileDialog.getOpenFileName", return_value=("", "")) as choose:
            names["Choose a file"].click()
        choose.assert_called_once()
        hero.active = True
        image = hero.grab().toImage()
        hero.active = False
        calm = hero.grab().toImage()
        self.assertNotEqual(image, calm)

    def test_fold_is_remembered(self):
        self.open()
        self.w.ribbon_bar.fold(True)
        self.assertEqual(str(self.w.settings.value("ribbonFolded")), "1")
        again = Window(self.w.settings, self.w.data)
        try:
            self.assertTrue(again.ribbon_bar.folded)
        finally:
            again.close()
        self.w.ribbon_bar.fold(False)
        self.assertEqual(str(self.w.settings.value("ribbonFolded")), "0")

    def test_double_click_and_ctrl_f1_fold(self):
        self.open()
        tab = self.w.tabs["Pages"]
        QTest.mouseDClick(tab, Qt.MouseButton.LeftButton)
        self.assertTrue(self.w.ribbon_bar.folded)
        QTest.mouseDClick(tab, Qt.MouseButton.LeftButton)
        self.assertFalse(self.w.ribbon_bar.folded)
        self.assertEqual(self.w.group, "Pages")
        # A window that is not on screen gets no key presses, so start the shortcut itself.
        key = next(s for s in self.w.findChildren(QShortcut) if s.key() == QKeySequence("Ctrl+F1"))
        key.activated.emit()
        self.assertTrue(self.w.ribbon_bar.folded)
        key.activated.emit()
        self.assertFalse(self.w.ribbon_bar.folded)

    def test_forget_recent_files(self):
        first, second = self.make("one.pdf"), self.make("two.pdf")
        self.w.recent.entries = [dict(path=str(first), page=0), dict(path=str(second), page=2)]
        self.w.show_file_page()
        page = self.w.file_page
        self.assertEqual(page.recent.count(), 2)
        page.forget(page.recent.item(0))
        self.assertEqual([e["path"] for e in self.w.recent.entries], [str(second)])
        self.assertEqual(page.recent.count(), 1)
        self.assertTrue(page.clear_button.isVisible())
        page.clear_button.click()
        self.assertEqual(self.w.recent.entries, [])
        self.assertTrue(page.empty.isVisible())
        self.assertFalse(page.clear_button.isVisible())

    def test_icons_are_reused(self):
        self.assertEqual(widgets.icon("Save").cacheKey(), widgets.icon("Save").cacheKey())
        self.assertNotEqual(widgets.icon("Save").cacheKey(), widgets.icon("Save", "#c62828").cacheKey())


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(FrameTests):
        setattr(FrameTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
