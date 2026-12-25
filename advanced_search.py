"""Read-only search within one open PDF. No index is written to disk."""
from html import escape
import pymupdf as pdf
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QLineEdit, QCheckBox, QListWidget, QListWidgetItem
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
        self.doc = window.doc.pdf
        self.setWindowTitle("Advanced search")
        self.resize(730, 490)
        layout = vbox(self, (20,18,20,16), 12)
        self.query = QLineEdit(query)
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("Find a word or phrase in this PDF")
        self.query.setAccessibleName("Find a word or phrase")
        layout.addWidget(self.query)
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
        layout.addWidget(self.status)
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
        self.finished.connect(lambda: self.timer.stop())
        self.query.textChanged.connect(self.reset_search)
        self.query.returnPressed.connect(self.open_result)
        self.query.selectAll()
        self.reset_search()

    def reset_search(self):
        self.timer.stop()
        self.results.clear()
        self.open_button.setEnabled(False)
        self.page = 0
        self.skipped = 0
        self.selected = {k for k,v in self.options.items() if v.isChecked()}
        term = self.query.text().strip()
        if not term:
            self.status.setText("Enter a search term.")
        elif not self.selected.intersection(("Page text","Bookmarks","Comments","Form values")):
            self.status.setText("Choose at least one place to search.")
        else:
            self.pattern = paragraphs.pattern(term, "Match case" in self.selected, "Whole words" in self.selected)
            self.status.setText("Searching…")
            self.timer.start(190)

    def step(self):
        if self.page == 0:
            self.bookmarks = {}
            if "Bookmarks" in self.selected:
                try:
                    for _, title, n in self.doc.get_toc():
                        if 1 <= n <= len(self.doc):
                            self.bookmarks.setdefault(n-1, []).append(title)
                except Exception:
                    self.status.setText("Cannot read bookmarks. Clear Bookmarks to continue.")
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
                item = QListWidgetItem(f"Page {self.page+1}   ·   {kind}   ·   {preview}")
                item.setToolTip("<p>"+escape(preview)+"</p>")
                item.setData(Qt.ItemDataRole.UserRole, (self.page, box))
                self.results.addItem(item)
                if self.results.count() == 1:
                    self.results.setCurrentRow(0)
                if self.results.count() >= self.limit:
                    self.status.setText(f"Showing the first {self.limit} results. Narrow your search.")
                    return
        except (RuntimeError, ValueError, IndexError, KeyError):
            self.skipped += 1
        self.page += 1
        count = self.results.count()
        status = f"{count} matching item{'s' if count != 1 else ''}"
        if self.page < len(self.doc):
            status += f"   ·   Searching page {self.page+1} of {len(self.doc)}"
            self.timer.start(1)
        if self.skipped:
            status += f"   ·   Incomplete pages: {self.skipped}"
        self.status.setText(status)

    def open_result(self):
        item = self.results.currentItem()
        if item is not None:
            self.target = item.data(Qt.ItemDataRole.UserRole)
            self.accept()
