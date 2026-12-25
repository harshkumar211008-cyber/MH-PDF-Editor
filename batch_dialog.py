"""The window for doing one job on many files."""
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QComboBox, QFileDialog, QLineEdit, QListWidget,
    QListWidgetItem, QProgressBar)

import batch
import protection
from convert import FILTER, READABLE
from widgets import INK, MUTED, button, hbox, icon, label, vbox

TIPS = {"pdf": "Word, Excel, PowerPoint, web pages, text and pictures each become a PDF.",
        "lock": "Each copy opens only with the password you choose. Other files become PDFs first.",
        "unlock": "Enter the password these PDFs share. Files with another password are listed as failed.",
        "docx": "Complex layouts can shift, so check the results.",
        "jpg": "Each file gets its own folder with one picture per page."}


class BatchDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.running = self.cancelled = False
        self.folder = None
        self.setWindowTitle("Many files")
        self.setAcceptDrops(True)
        self.resize(640, 520)
        col = vbox(self, (22, 20, 22, 18), 11)
        col.addWidget(label("Do one job on many files", 21, INK, 600))
        self.tip = label("", 13, MUTED)
        self.tip.setWordWrap(True)
        row = hbox(gap=10)
        self.action = QComboBox()
        self.action.setAccessibleName("Job")
        self.action.setMinimumHeight(36)
        for key, title in batch.ACTIONS:
            self.action.addItem(title, key)
        self.password, self.confirm = QLineEdit(), QLineEdit()
        row.addWidget(self.action, 1)
        for field, hint in ((self.password, "Password"), (self.confirm, "Type it again")):
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setPlaceholderText(hint)
            field.setAccessibleName(hint)
            field.setMinimumHeight(36)
            field.textChanged.connect(self.update_state)
            row.addWidget(field, 1)
        col.addLayout(row)
        col.addWidget(self.tip)
        self.files = QListWidget()
        self.files.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.files.setAccessibleName("Files")
        self.files.itemSelectionChanged.connect(self.update_state)
        col.addWidget(self.files, 1)
        row = hbox(gap=8)
        self.add_button = button("Add files…", "Plus", self.pick, style="outline")
        self.remove_button = button("Remove", "Trash2", self.remove)
        self.note = label("", 13, MUTED)
        row.addWidget(self.add_button)
        row.addWidget(self.remove_button)
        row.addWidget(self.note)
        row.addStretch()
        col.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.hide()
        col.addWidget(self.bar)
        row = hbox(gap=8)
        self.open_button = button("Open folder", "FolderOpen", self.show_folder, style="outline")
        self.open_button.hide()
        row.addWidget(self.open_button)
        row.addStretch()
        self.close_button = button("Close", None, self.reject)
        self.start_button = button("Choose folder and start", "Check", self.start, style="primary")
        row.addWidget(self.close_button)
        row.addWidget(self.start_button)
        col.addLayout(row)
        self.action.currentIndexChanged.connect(self.update_state)
        self.update_state()

    def paths(self):
        return [self.files.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.files.count())]

    def add(self, paths):
        known = {str(p).casefold() for p in self.paths()}
        for path in map(Path, paths):
            if path.suffix.casefold() in READABLE and str(path).casefold() not in known:
                known.add(str(path).casefold())
                item = QListWidgetItem(icon("FileText"), path.name)
                item.setToolTip(str(path))
                item.setData(Qt.ItemDataRole.UserRole, str(path))
                self.files.addItem(item)
        self.update_state()

    def pick(self):
        self.add(QFileDialog.getOpenFileNames(self, "Add files", "", FILTER)[0])

    def remove(self):
        for item in self.files.selectedItems():
            self.files.takeItem(self.files.row(item))
        self.update_state()

    def update_state(self, *_):
        action, count = self.action.currentData(), self.files.count()
        self.password.setVisible(action in ("lock", "unlock"))
        self.confirm.setVisible(action == "lock")
        self.tip.setText(TIPS[action]+" Your original files are not changed.")
        problem = "" if count else "Add files, or drop them here."
        if count and action in ("lock", "unlock"):
            try:
                protection.check(self.password.text())
                if action == "lock" and self.password.text() != self.confirm.text():
                    problem = "Type the same password twice."
            except ValueError:
                problem = "Enter a password of up to 40 characters."
        self.note.setText(problem or f"{count} file{'s' if count != 1 else ''}")
        self.start_button.setEnabled(not problem and not self.running)
        self.remove_button.setEnabled(bool(self.files.selectedItems()) and not self.running)
        for item in (self.add_button, self.action, self.password, self.confirm):
            item.setEnabled(not self.running)

    def start(self):
        first = Path(self.paths()[0]).parent
        folder = QFileDialog.getExistingDirectory(self, "Choose where to save the results", str(first))
        if folder:
            self.work(folder)

    def work(self, folder):
        paths = self.paths()
        self.running, self.cancelled, self.folder = True, False, folder
        self.bar.setRange(0, len(paths))
        self.bar.show()
        self.close_button.setText("Cancel")
        self.update_state()

        def tick():
            QApplication.processEvents()
            return not self.cancelled

        def report(number, name):
            self.bar.setValue(number)
            self.note.setText(f"{number+1} of {len(paths)}: {name}")
        try:
            results = batch.run(paths, folder, self.action.currentData(), self.password.text(),
                                self.win.data.root/"Temp", tick, report)
        finally:
            self.running = False
            self.bar.hide()
            self.close_button.setText("Close")
            self.update_state()
        done = sum(bool(made) for _, made, _ in results)
        for i, (source, made, note) in enumerate(results):
            item = self.files.item(i)
            item.setText(f"{source.name}   →   {Path(made).name if made else note}")
            item.setIcon(icon("Check", "#078167") if made else icon("Minus" if not note.startswith("Failed") else "X", "#c4202b" if note.startswith("Failed") else "#59756e"))
            item.setToolTip(str(made or note))
        self.note.setText(f"{done} of {len(results)} done.")
        self.open_button.setVisible(bool(done))
        return results

    def show_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def reject(self):
        if self.running:
            self.cancelled = True
        else:
            self.password.clear()
            self.confirm.clear()
            super().reject()

    def dragEnterEvent(self, e):
        if not self.running and any(Path(u.toLocalFile()).suffix.casefold() in READABLE for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add([u.toLocalFile() for u in e.mimeData().urls()])
        e.acceptProposedAction()
