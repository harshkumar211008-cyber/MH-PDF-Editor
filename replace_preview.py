"""Choose individual matches before changing the open PDF."""
from html import escape

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHeaderView, QTableWidget,
                               QTableWidgetItem)
import objects
import paragraphs
from widgets import button, label, hbox, vbox, MUTED


def candidates(page, pattern):
    for i, block in enumerate(paragraphs.items(page)):
        text = block["text"]
        for match in pattern.finditer(text):
            yield (i, text), match
    for xref, _, meta, _ in objects.listing(page.parent, page):
        if meta and meta["kind"] == "Text":
            text = meta["text"]
            for match in pattern.finditer(text):
                yield ("mark", xref, text), match


class ReplacePreview(QDialog):
    def __init__(self, bar):
        super().__init__(bar.win)
        self.setWindowTitle("Preview replacements")
        self.resize(860, 560)
        self.model = bar.win.doc
        self.rev = self.model.rev
        self.pattern, self.new = bar.finder(), bar.new.text()
        self.pages = sorted({p for p, _ in bar.hits})
        self.cursor = self.count = 0
        self.rows = []
        self.complete = False
        layout = vbox(self, (20,18,20,16), 10)
        layout.addWidget(label("Review changes", 20, weight=600))
        layout.addWidget(label("Check the matches to change. Each row previews one occurrence. Ctrl+Z undoes the group.",13,MUTED))
        tools = hbox(gap=8)
        self.all_button = button("Select all", None, lambda: self.toggle(True))
        self.clear_button = button("Clear all", None, lambda: self.toggle(False))
        self.status = label("Finding editable matches…",13,MUTED)
        tools.addWidget(self.all_button)
        tools.addWidget(self.clear_button)
        tools.addStretch()
        tools.addWidget(self.status)
        layout.addLayout(tools)
        self.table = QTableWidget(0,4)
        self.table.setAccessibleName("Replacements. Press Space to toggle the selected row.")
        self.table.setHorizontalHeaderLabels(["Use","Page","Before","After"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        head = self.table.horizontalHeader()
        head.setHighlightSections(False)
        self.table.setColumnWidth(0,55)
        self.table.setColumnWidth(1,65)
        for col in (2,3):
            head.setSectionResizeMode(col,QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table,1)
        self.detail = label("",14)
        self.detail.setTextFormat(Qt.TextFormat.RichText)
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(62)
        layout.addWidget(self.detail)
        footer = hbox(gap=10)
        footer.addWidget(label("Text preview only. Check the layout after applying.",12,MUTED))
        footer.addStretch()
        footer.addWidget(button("Cancel",None,self.reject))
        self.apply_button = button("Replace selected",None,self.accept,style="primary")
        footer.addWidget(self.apply_button)
        layout.addLayout(footer)
        self.table.currentCellChanged.connect(self.show_detail)
        self.table.itemChanged.connect(self.checked)
        self.refresh()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        self.finished.connect(self.timer.stop)
        self.timer.start(1)

    def step(self):
        if self.cursor < len(self.pages):
            number = self.pages[self.cursor]
            self.status.setText(f"Checking page {number+1}…")
            try:
                self.table.blockSignals(True)
                for key, match in candidates(self.model.pdf[number],self.pattern):
                    self.add_row(number,key,match)
            except Exception as exc:
                self.timer.stop()
                self.status.setText("Preview stopped")
                self.detail.setText(f"Could not read page {number+1}. {escape(str(exc))}")
                return
            finally:
                self.table.blockSignals(False)
            self.cursor += 1
            if self.cursor < len(self.pages):
                return
        self.timer.stop()
        self.complete = True
        self.refresh()
        if self.rows:
            self.table.setCurrentCell(0,0)
            self.table.setFocus()
        else:
            self.detail.setText("No editable matches. Form answers and comments need their own editing tools.")

    def add_row(self, number, key, match):
        i = len(self.rows)
        text = match.string
        a,b = match.span()
        left = ("…" if a>24 else "")+text[max(0,a-24):a]
        right = text[b:b+24]+("…" if b+24<len(text) else "")
        self.rows.append((number,key,a,b))
        self.table.insertRow(i)
        for col, value in enumerate(("",str(number+1),left+text[a:b]+right,left+self.new+right)):
            cell = QTableWidgetItem(value.replace("\n"," "))
            if col==0:
                cell.setCheckState(Qt.CheckState.Checked)
            elif col==1:
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                cell.setToolTip("<p>"+escape(value)+"</p>")
            self.table.setItem(i,col,cell)
        self.count += 1

    def show_detail(self, row, *_):
        if row < 0:
            return
        number,key,a,b = self.rows[row]
        text = key[-1]
        left,right = escape(text[max(0,a-55):a]),escape(text[b:b+55])
        old = escape(text[a:b][:100])
        new = escape(self.new[:100]) if self.new else "<i>[delete]</i>"
        self.detail.setText(f"Before &nbsp; {left}<b>{old}</b>{right}<br>After &nbsp;&nbsp;&nbsp; {left}<b>{new}</b>{right}")

    def refresh(self):
        self.all_button.setEnabled(self.complete and self.count<len(self.rows))
        self.clear_button.setEnabled(self.complete and self.count>0)
        self.apply_button.setEnabled(self.complete and self.count>0)
        if self.complete:
            self.status.setText(f"{self.count} of {len(self.rows)} selected")
            verb = "Replace" if self.new else "Delete"
            self.apply_button.setText(f"{verb} selected ({self.count})")

    def checked(self, item):
        if item.column()==0:
            self.count += 1 if item.checkState()==Qt.CheckState.Checked else -1
            self.refresh()

    def toggle(self, enabled):
        state = Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked
        self.table.blockSignals(True)
        try:
            for row in range(len(self.rows)):
                self.table.item(row,0).setCheckState(state)
        finally:
            self.table.blockSignals(False)
        self.count = len(self.rows) if enabled else 0
        self.refresh()

    def selection(self):
        chosen = {}
        for i,(number,key,a,_) in enumerate(self.rows):
            if self.table.item(i,0).checkState()==Qt.CheckState.Checked:
                chosen.setdefault(number,{}).setdefault(key,set()).add(a)
        return chosen
