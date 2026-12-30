"""Read-only search in the current PDF or selected local PDFs. No index is written to disk."""
from collections import Counter
from pathlib import Path
from html import escape
import pymupdf as pdf
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QLineEdit, QCheckBox, QListWidget, QListWidgetItem
from widgets import button, label, hbox, vbox, MUTED
import joined
import paragraphs


def sources(page, selected, bookmarks):
    # The display list uses displayed coordinates. Exclude annotation appearances
    # so a field cannot bypass the form filter or the password exclusion.
    if "Page text" in selected:
        display = page.get_displaylist(annots=False)
        raw = display.get_textpage()
        text = raw if hasattr(raw, "extractBLOCKS") else pdf.TextPage(raw)
        for block in text.extractBLOCKS():
            if block[6] == 0:
                yield "Page text", block[4], pdf.Rect(block[:4])
    if "Bookmarks" in selected:
        for title in bookmarks.get(page.number, ()):
            yield "Bookmark", title, None
    if "Comments" in selected:
        for note in page.annots():
            value = note.info.get("content")
            if value:
                yield "Comment", value, note.rect * page.rotation_matrix
    if "Form values" in selected:
        for field in page.widgets():
            if field.field_type not in (pdf.PDF_WIDGET_TYPE_TEXT, pdf.PDF_WIDGET_TYPE_COMBOBOX,
                                        pdf.PDF_WIDGET_TYPE_LISTBOX):
                continue
            if field.field_type == pdf.PDF_WIDGET_TYPE_TEXT and field.field_flags & pdf.PDF_TX_FIELD_IS_PASSWORD:
                continue
            if field.field_value:
                yield "Form", str(field.field_value), field.rect * page.rotation_matrix


class AdvancedSearch(QDialog):
    limit = 2000

    def __init__(self, window, query=""):
        super().__init__(window)
        self.current_doc = window.doc.pdf if window.doc else None
        self.open_docs = {s.path.resolve():s.doc.pdf for s in window.sessions if s.path.is_absolute()}
        self.owned = None
        self.target_path = None
        self.setWindowTitle("Advanced search")
        self.resize(800, 550)
        layout = vbox(self, (20,18,20,16), 12)
        self.query = QLineEdit(query)
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("Find a word or phrase in this PDF")
        self.query.setAccessibleName("Find a word or phrase")
        layout.addWidget(self.query)
        scope = hbox(gap=10)
        self.choose_button = button("Choose PDFs…", None, self.choose_files, "Select local PDF files to search")
        self.current_button = button("Current PDF", None, lambda: self.set_files([]))
        self.scope = label("", 13, MUTED)
        scope.addWidget(self.choose_button)
        scope.addWidget(self.current_button)
        scope.addWidget(self.scope, 1)
        self.stop_button = button("Stop", None, self.stop_search, "Stop scanning and keep matches")
        scope.addWidget(self.stop_button)
        layout.addLayout(scope)
        self.query.setFocus()
        self.options = {}
        for names, enabled in ((("Page text","Bookmarks","Comments","Form values"),True),
                               (("Match case","Whole words"),False)):
            row = hbox(gap=16)
            for name in names:
                box = QCheckBox(name)
                box.setChecked(enabled)
                box.toggled.connect(self.reset_search)
                self.options[name] = box
                row.addWidget(box)
            row.addStretch()
            layout.addLayout(row)
        self.status = label("", 13, MUTED)
        progress = hbox(gap=8)
        progress.addWidget(self.status, 1)
        self.issue_button = button("Details", None, self.show_issues)
        progress.addWidget(self.issue_button)
        layout.addLayout(progress)
        self.results = QListWidget()
        self.results.setAccessibleName("Search results")
        self.results.itemActivated.connect(self.open_result)
        layout.addWidget(self.results, 1)
        row = hbox(gap=10)
        row.addWidget(label("For image-only pages, run Recognize text first.", 12, MUTED))
        row.addStretch()
        row.addWidget(button("Close", None, self.reject))
        self.open_button = button("Go to result", None, self.open_result, style="primary")
        self.results.currentRowChanged.connect(lambda i: self.open_button.setEnabled(i >= 0))
        row.addWidget(self.open_button)
        layout.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.step)
        self.finished.connect(self.release)
        self.query.textChanged.connect(self.reset_search)
        self.query.returnPressed.connect(self.open_result)
        self.query.selectAll()
        self.set_files([])

    def choose_files(self):
        names, _ = QFileDialog.getOpenFileNames(self, "Choose PDFs to search", "", "PDF files (*.pdf)")
        if names:
            self.set_files(names)
            self.query.setFocus()

    def set_files(self, paths):
        self.paths = list(dict.fromkeys(Path(p).absolute() for p in paths))
        counts = Counter(p.name.casefold() for p in self.paths)
        self.labels = {p: (f"{p.parent.name}/{p.name}" if counts[p.name.casefold()] > 1 else p.name)
                       for p in self.paths}
        self.current_button.setEnabled(self.current_doc is not None and bool(self.paths))
        if self.paths:
            n = len(self.paths)
            self.scope.setText(f"{n} PDF{'s' if n != 1 else ''} selected")
            self.query.setPlaceholderText("Find a word or phrase in the selected PDFs")
        else:
            self.scope.setText("Current PDF" if self.current_doc is not None else "No PDFs selected")
            self.query.setPlaceholderText("Find a word or phrase in this PDF")
        self.scope.setToolTip("<pre>"+escape("\n".join(map(str, self.paths)))+"</pre>")
        self.reset_search()

    def release(self):
        self.timer.stop()
        self.stop_button.setEnabled(False)
        if self.owned is not None:
            self.owned.close()
            self.owned = None
        self.doc = None

    def stop_search(self):
        self.release()
        self.status.setText(f"Stopped · {self.results.count()} results so far")

    def issue(self, reason):
        name = str(self.path) if self.path else "Current PDF"
        self.issues.append(f"{name} — {reason}")
        self.issue_button.setText(f"Details ({len(self.issues)})")
        self.issue_button.setToolTip("<pre>"+escape("\n".join(self.issues[:10]))+"</pre>")
        self.issue_button.show()

    def show_issues(self):
        box = QMessageBox(self)
        box.setWindowTitle("Search details")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("Some files or pages could not be searched completely.\n\n"+"\n".join(self.issues[:3]))
        if len(self.issues) > 3:
            box.setDetailedText("\n".join(self.issues))
        box.exec()

    @staticmethod
    def stamp(path):
        stat = path.stat()
        return stat.st_size, stat.st_mtime_ns

    def start_file(self):
        self.path = self.paths[self.file_index] if self.paths else None
        self.file_stamp = None
        self.doc = self.open_docs.get(self.path.resolve()) if self.path else self.current_doc
        if self.doc is None:
            if self.path.suffix.lower() != ".pdf" or not self.path.is_file():
                self.issue("Missing or not a PDF")
                return False
            self.file_stamp = self.stamp(self.path)
            self.owned = pdf.open(str(self.path), filetype="pdf")
            if not self.owned.is_pdf or not len(self.owned):
                self.issue("Not a readable PDF")
                return False
            if self.owned.needs_pass or self.owned.metadata.get("encryption"):
                self.issue("Protected PDF. Open it with the password first.")
                return False
            self.doc = self.owned
        self.bookmarks = {}
        if "Bookmarks" in self.selected:
            try:
                for _, title, n in self.doc.get_toc():
                    if 1 <= n <= len(self.doc):
                        self.bookmarks.setdefault(n-1, []).append(title)
            except Exception as exc:
                self.issue(f"Bookmarks unavailable: {exc}")
        return True

    def next_file(self):
        self.release()
        self.file_index += 1
        self.page = 0
        if self.file_index < len(self.paths):
            self.stop_button.setEnabled(True)
            self.timer.start(1)
        else:
            count = self.results.count()
            suffix = f" · {len(self.paths)} files selected" if self.paths else ""
            self.status.setText(f"{count} matching item{'s' if count != 1 else ''}{suffix}")

    def reset_search(self):
        self.release()
        self.issues = []
        self.issue_button.hide()
        self.file_index = 0
        self.results.clear()
        self.open_button.setEnabled(False)
        self.page = 0
        self.selected = {k for k,v in self.options.items() if v.isChecked()}
        term = self.query.text().strip()
        if not self.paths and self.current_doc is None:
            self.status.setText("Choose PDFs to start a search.")
        elif not term:
            self.status.setText("Enter a search term.")
        elif not self.selected.intersection(("Page text","Bookmarks","Comments","Form values")):
            self.status.setText("Choose at least one place to search.")
        else:
            self.pattern = paragraphs.pattern(term, "Match case" in self.selected, "Whole words" in self.selected)
            self.status.setText("Searching…")
            self.stop_button.setEnabled(True)
            self.timer.start(190)

    def step(self):
        if self.page == 0:
            try:
                ready = self.start_file()
            except Exception as exc:
                self.issue(f"Cannot open PDF: {exc}")
                ready = False
            if not ready:
                self.next_file()
                return
        try:
            page = self.doc[self.page]
            for kind, value, box in sources(page, self.selected, self.bookmarks):
                value = " ".join(joined.clean(value).split())
                match = self.pattern.search(value)
                if not match:
                    continue
                start = max(0, match.start()-26)
                preview = ("…" if start else "") + value[start:start+105]
                if len(value) > start+105:
                    preview += "…"
                prefix = self.labels[self.path]+"   ·   " if self.path else ""
                item = QListWidgetItem(f"{prefix}Page {self.page+1}   ·   {kind}   ·   {preview}")
                item.setToolTip("<p>"+escape(str(self.path)+" — "+preview if self.path else preview)+"</p>")
                item.setData(Qt.ItemDataRole.UserRole, (self.page, box))
                item.setData(Qt.ItemDataRole.UserRole+1, (self.path, self.file_stamp))
                self.results.addItem(item)
                if self.results.count() == 1:
                    self.results.setCurrentRow(0)
                if self.results.count() >= self.limit:
                    self.release()
                    self.status.setText(f"Showing the first {self.limit} results. Narrow your search.")
                    return
        except Exception as exc:
            self.issue(f"Page {self.page+1} incomplete: {exc}")
        self.page += 1
        if self.page == len(self.doc):
            self.next_file()
            return
        prefix = f"PDF {self.file_index+1} of {len(self.paths)} · " if self.paths else ""
        self.status.setText(f"{prefix}Searching page {self.page+1} of {len(self.doc)} · {self.results.count()} results")
        self.timer.start(1)

    def open_result(self):
        item = self.results.currentItem()
        if item is None:
            return
        self.target_path, stamp = item.data(Qt.ItemDataRole.UserRole+1)
        if stamp is not None:
            try:
                if self.stamp(self.target_path) != stamp:
                    self.status.setText("File changed. Search again before opening this result.")
                    self.release()
                    return
            except OSError:
                self.release()
                self.status.setText("File no longer available. Choose PDFs again.")
                return
        self.target = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
