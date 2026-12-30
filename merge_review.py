"""Review a combined draft before opening it in a new tab."""
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QDialog, QListWidget, QListWidgetItem
from canvas import render
from widgets import label, button, vbox, hbox, MUTED


class MergeReview(QDialog):
    def __init__(self, parent, pdf, labels):
        super().__init__(parent)
        self.pdf = pdf
        self.resize(800,560)
        self.setWindowTitle("Merge PDFs")
        layout = vbox(self,(18,18,18,18),10)
        layout.addWidget(label("Choose pages to keep",20,weight=600))
        layout.addWidget(label("Uncheck pages to leave out. Opens a new tab. Digital signatures do not transfer.",13,MUTED))
        tools = hbox(gap=8)
        tools.addWidget(button("Select all",None,lambda:self.toggle(True)))
        tools.addWidget(button("Clear all",None,lambda:self.toggle(False)))
        tools.addStretch()
        self.status = label("",13,MUTED)
        tools.addWidget(self.status)
        layout.addLayout(tools)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setMovement(QListWidget.Movement.Static)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setIconSize(QSize(115,138))
        self.grid.setGridSize(QSize(170,202))
        self.grid.setAccessibleName("Pages to merge. Use Space to include or exclude a page.")
        for name,n in labels:
            short = name if len(name)<=17 else name[:14]+"…"
            item = QListWidgetItem(f"{short}\nPage {n}",self.grid)
            item.setToolTip(f"{name} · Page {n}")
            item.setCheckState(Qt.CheckState.Checked)
        layout.addWidget(self.grid,1)
        bottom = hbox(gap=8)
        bottom.addStretch()
        bottom.addWidget(button("Cancel",None,self.reject))
        self.apply_button = button("Merge selected",None,self.accept,style="primary")
        bottom.addWidget(self.apply_button)
        layout.addLayout(bottom)
        self.grid.itemChanged.connect(self.update_count)
        self.update_count()
        self.grid.setCurrentRow(0)
        self.grid.setFocus()
        self.index = 0
        self.timer = QTimer(self,interval=10)
        self.timer.timeout.connect(self.thumbnail)
        self.finished.connect(self.timer.stop)
        self.timer.start()

    def thumbnail(self):
        if self.index >= len(self.pdf):
            self.timer.stop()
            return
        i = self.index
        self.index += 1
        item = self.grid.item(i)
        try:
            page = self.pdf[i]
            pic = render(page,220/max(page.rect.width,page.rect.height))
            self.grid.blockSignals(True)
            item.setIcon(QIcon(pic))
        except Exception as exc:
            item.setToolTip(f"Preview unavailable. {exc}")
        finally:
            self.grid.blockSignals(False)

    def toggle(self,checked):
        self.grid.blockSignals(True)
        try:
            for i in range(self.grid.count()):
                self.grid.item(i).setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        finally:
            self.grid.blockSignals(False)
        self.update_count()

    def selected(self):
        return [i for i in range(self.grid.count()) if self.grid.item(i).checkState()==Qt.CheckState.Checked]

    def update_count(self):
        count = len(self.selected())
        self.status.setText(f"{count} of {self.grid.count()} selected")
        self.apply_button.setEnabled(bool(count))
