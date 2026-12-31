"""The window frame: the ribbon of tabs and named groups, and the File page.

The ribbon is built from one table. A tool can sit on more than one tab; all its buttons
light up together. The rest of the app keeps using window.tools, window.commands and window.tab().
"""
from time import monotonic

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import (QApplication, QFrame, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import theme
from canvas import LABELS, TOOLS
from widgets import HAND, INK, MUTED, hbox, icon, label, vbox

# Tab -> [(group, large buttons, small buttons)]. Keys are tools (canvas.TOOLS) or commands.
RIBBON = {
    "Home": [("Mode", ["Hand", "Edit"], []),
             ("Add", ["Text", "Sign", "Stamp", "Image"], []),
             ("Mark", ["Highlight"], ["Note", "Tick", "Whiteout"]),
             ("Pages", ["Organize"], ["Rotate", "Insert", "Delete page"]),
             ("View", [], ["Fit page", "Fit width", "Actual size", "Page panel", "Read aloud", "Two pages", "Book view"])],
    "Edit": [("Text", ["Edit", "Text"], ["Find and replace", "Fix marks", "Table"]),
             ("Pictures", ["Image", "Sign", "Stamp"], ["QR code", "Snapshot"]),
             ("Marks", ["Tick", "Link", "Whiteout"], [])],
    "Comment": [("Mark text", ["Highlight"], ["Underline", "Strike"]),
                ("Draw", ["Draw"], ["Line", "Arrow", "Box", "Oval"]),
                ("Notes", ["Note", "Comments"], [])],
    "Pages": [("Arrange", ["Organize", "Insert", "Extract", "Split"], []),
              ("Turn", ["Rotate"], ["Straighten", "Crop"]),
              ("Layout", ["Page size", "Header and footer"], ["Number pages", "Watermark", "Bookmarks"]),
              ("Check", ["Compare"], [])],
    "Convert": [("Make PDF", ["From files", "Combine", "Scan photos"], []),
                ("Save as", ["Convert", "Excel tables"], []),
                ("Scans", ["Recognize text"], ["Compress", "Archive copy"]),
                ("File", ["Properties", "Many files"], ["Attach file"])],
    "Protect": [("Lock", ["Protect PDF", "Remove password"], []),
                ("Hide", ["Redact", "Private details"], []),
                ("Signatures", ["Certificate", "Verify signatures"], [])],
    "Forms": [("Make", ["Find fields"], ["Text field", "Checkbox", "Drop-down"]),
              ("Fill", ["Fill form", "Fill from a list"], []),
              ("Change", ["Edit field"], ["Flatten copy"])],
}
# Shorter or clearer names on the buttons. The keys stay what other code calls them.
NAMES = {**LABELS, "Protect PDF": "Password", "Recognize text": "Read scans", "Convert": "Word, Excel and more",
         "Excel tables": "Excel tables", "Verify signatures": "Verify", "Edit field": "Change field",
         "From files": "Files to PDF", "Many files": "Many files", "Find and replace": "Find and replace"}
OLD = {"Annotate": "Comment", "Document": "Convert"}
GRAY = "#45484c"


def two_lines(text):
    """Long names go on two lines, split near the middle, as in office programs."""
    words = text.split()
    if len(text) <= 9 or len(words) < 2:
        return text
    best = min(range(1, len(words)), key=lambda n: abs(len(" ".join(words[:n]))-len(" ".join(words[n:]))))
    return " ".join(words[:best])+"\n"+" ".join(words[best:])


class Ribbon(QWidget):
    def __init__(self, window, actions, tips):
        super().__init__()
        self.window_ = window
        self.actions, self.tips = actions, tips
        self.made, self.glyphs, self.folded = {}, {}, False
        self.setObjectName("ribbon")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        col = vbox(self)
        top = QWidget()
        top.setObjectName("ribbontabs")
        row = hbox(top, (8, 0, 8, 0), 2)
        file = self.file = QPushButton("File")
        file.setObjectName("filetab")
        file.setCursor(HAND)
        file.setToolTip("New, open, save, print, recent files and settings")
        file.clicked.connect(lambda: window.show_file_page())
        row.addWidget(file)
        self.tabs = {}
        for name in RIBBON:
            tab = QPushButton(name)
            tab.setObjectName("ribbontab")
            tab.setCheckable(True)
            tab.setCursor(HAND)
            tab.clicked.connect(lambda _=False, key=name: self.pick(key))
            tab.installEventFilter(self)
            row.addWidget(tab)
            self.tabs[name] = tab
        row.addStretch()
        finder = QPushButton(" Find a tool")
        finder.setObjectName("finder")
        finder.setIcon(icon("Search", GRAY, 15))
        finder.setCursor(HAND)
        finder.setToolTip("Search every tool by name  (Ctrl+K)")
        finder.clicked.connect(lambda: window.tool_search())
        row.addWidget(finder)
        self.folder = QToolButton()
        self.folder.setAutoRaise(True)
        self.folder.setCursor(HAND)
        self.folder.clicked.connect(lambda: self.fold(not self.folded))
        row.addWidget(self.folder)
        col.addWidget(top)
        self.pages = QStackedWidget()
        self.page_of = {}
        for name, groups in RIBBON.items():
            page = QWidget()
            line = hbox(page, (6, 3, 6, 3), 0)
            for number, (title, large, small) in enumerate(groups):
                if number:
                    line.addWidget(self.divider())
                line.addWidget(self.group(title, large, small))
            line.addStretch()
            self.pages.addWidget(page)
            self.page_of[name] = page
        self.scroll = QScrollArea()
        self.scroll.setObjectName("ribbonpage")
        self.scroll.setWidget(self.pages)
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setFixedHeight(92)
        col.addWidget(self.scroll)
        self.before, self.pressed = False, 0.0
        self.fold(str(window.settings.value("ribbonFolded", "0")) == "1", remember=False)

    def divider(self):
        line = QFrame()
        line.setObjectName("rule")
        line.setFixedWidth(1)
        line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        return line

    def group(self, title, large, small):
        box = QWidget()
        col = vbox(box, (4, 0, 4, 0), 0)
        row = hbox(gap=2)
        for key in large:
            row.addWidget(self.make(key, True), 0, Qt.AlignmentFlag.AlignTop)
        for start in range(0, len(small), 3):
            column = QVBoxLayout()
            column.setSpacing(0)
            column.setContentsMargins(0, 0, 0, 0)
            for key in small[start:start+3]:
                column.addWidget(self.make(key, False))
            column.addStretch()
            row.addLayout(column)
        col.addLayout(row, 1)
        name = label(title, 11, MUTED)
        name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        name.setFixedHeight(16)
        col.addWidget(name)
        return box

    def make(self, key, large):
        window = self.window_
        if key in TOOLS:
            glyph, tip = TOOLS[key]
            action = lambda: window.select(key)
        else:
            glyph, action = self.actions[key]
            tip = self.tips.get(key, NAMES.get(key, key))
        name = NAMES.get(key, key)
        btn = QToolButton()
        btn.setObjectName("big" if large else "small")
        btn.setText(two_lines(name) if large else name)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon if large else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        btn.setIconSize(QSize(24, 24) if large else QSize(16, 16))
        btn.setAutoRaise(True)
        btn.setCheckable(key in TOOLS)
        btn.setCursor(HAND)
        btn.setToolTip(f"{name}: {tip}" if tip and tip != name else name)
        btn.setAccessibleName(name)
        if large:
            btn.setMinimumWidth(58)
            btn.setFixedHeight(66)
        else:
            btn.setFixedHeight(23)
        btn.clicked.connect(lambda _=False: action())
        self.made.setdefault(key, []).append(btn)
        self.glyphs[key] = glyph
        self.paint(btn, key, False)
        return btn

    def paint(self, btn, key, chosen):
        size = btn.iconSize().width()
        btn.setIcon(icon(self.glyphs[key], theme.RED if chosen else GRAY, size))

    def buttons(self, key):
        return list(self.made.get(key, []))

    def show(self, name):
        self.pages.setCurrentWidget(self.page_of[name])
        for key, tab in self.tabs.items():
            tab.setChecked(key == name)
        self.fit()

    def mark(self, mode):
        for key, buttons in self.made.items():
            for btn in buttons:
                if btn.isCheckable():
                    btn.setChecked(key == mode)
                    self.paint(btn, key, key == mode)

    def pick(self, name):
        """A click on a tab shows its tools, unfolding the ribbon if it was folded."""
        if self.folded:
            self.fold(False)
        self.window_.tab(name)

    def eventFilter(self, obj, e):
        # A double-click on a tab folds or unfolds the ribbon, as in office programs.
        if e.type() == QEvent.Type.MouseButtonPress:
            # The first click of a double-click may already have unfolded the ribbon.
            self.before, self.pressed = self.folded, monotonic()
        elif e.type() == QEvent.Type.MouseButtonDblClick:
            recent = monotonic()-self.pressed < QApplication.doubleClickInterval()/1000
            self.fold(not (self.before if recent else self.folded))
            self.window_.tab(next(key for key, tab in self.tabs.items() if tab is obj))
            return True
        return False

    def fold(self, folded, remember=True):
        self.folded = folded
        if remember:
            self.window_.settings.setValue("ribbonFolded", "1" if folded else "0")
        self.scroll.setVisible(not folded)
        self.folder.setIcon(icon("ChevronDown" if folded else "ChevronUp", GRAY, 16))
        self.folder.setToolTip("Show the ribbon" if folded else "Fold the ribbon to leave more room for the page")

    def fit(self):
        """On a narrow window the small buttons show only their icons, so that every group stays in view."""
        page = self.pages.currentWidget()
        room = self.scroll.viewport().width() or self.width()
        smalls = [b for key, buttons in self.made.items() for b in buttons if b.objectName() == "small" and page.isAncestorOf(b)]
        for btn in smalls:
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        page.layout().activate()
        if page.sizeHint().width() > room:
            for btn in smalls:
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            page.layout().activate()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()


RIBBON_STYLE = """
QWidget#ribbon, QWidget#ribbontabs {background:#ffffff}
QScrollArea#ribbonpage, QScrollArea#ribbonpage > QWidget > QWidget {background:#ffffff}
QPushButton#ribbontab, QPushButton#filetab {border:0; border-bottom:2px solid transparent; border-radius:0;
    padding:7px 12px 6px 12px; font-size:13px; font-weight:500; color:#5f6368; background:transparent}
QPushButton#ribbontab:hover, QPushButton#filetab:hover {color:#1f2328; background:#f5f5f5}
QPushButton#ribbontab:checked {color:#b71c1c; border-bottom:2px solid #c62828; background:transparent}
QPushButton#filetab {color:#ffffff; background:#c52727; border-radius:5px; margin:4px 6px 4px 0; padding:3px 14px}
QPushButton#filetab:hover {background:#a51d1d; color:#ffffff}
QPushButton#finder {border:1px solid #e0e0e0; border-radius:6px; padding:3px 10px; color:#5f6368; background:#fafafa; font-size:12px}
QPushButton#finder:hover {border-color:#c2c2c2; color:#1f2328}
QToolButton#big, QToolButton#small {border:1px solid transparent; border-radius:6px; color:#1f2328; font-size:12px; background:transparent}
QToolButton#big {padding:3px 4px}
QToolButton#small {padding:1px 6px; text-align:left}
QToolButton#big:hover, QToolButton#small:hover {background:#f2f2f2}
QToolButton#big:pressed, QToolButton#small:pressed {background:#e6e6e6}
QToolButton#big:checked, QToolButton#small:checked {background:#fbe3e3; color:#b71c1c}
QToolButton#big:focus, QToolButton#small:focus {border:1px solid #e05252}
"""


class FilePage(QWidget):
    """The File tab: a page over the whole window with file commands on the left and recent files on the right."""

    def __init__(self, window):
        super().__init__()
        self.win = window
        self.setObjectName("filepage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = hbox(self)
        side = QWidget()
        side.setObjectName("fileside")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setFixedWidth(232)
        col = vbox(side, (12, 14, 12, 14), 2)
        back = QPushButton("  Back")
        back.setObjectName("fileback")
        back.setIcon(icon("ArrowLeft", "#ffffff", 18))
        back.setCursor(HAND)
        back.setToolTip("Back to the document  (Esc)")
        back.clicked.connect(window.hide_file_page)
        col.addWidget(back)
        col.addSpacing(10)
        self.entries, self.needs_file = [], []
        sections = [
            [("New PDF", "FilePlus", window.blank, False), ("Page setup", "FileCog", window.create_document, False),
             ("Open", "FolderOpen", window.choose, False)],
            [("Save", "Save", window.save, True), ("Save as", "FileDown", window.save_as, True),
             ("Save with a password", "LockKeyhole", window.protect, True), ("Convert or split", "FileOutput", window.export, True),
             ("Print", "Printer", window.print_pdf, True), ("Properties", "Info", window.properties, True),
             ("Close file", "X", window.close_file, True)],
            [("Dark mode", "Contrast", window.toggle_theme, False), ("Backups folder", "FolderOpen", window.open_backups, False),
             ("Find a tool", "Search", window.tool_search, False), ("Help", "CircleHelp", window.help, False)]]
        for number, section in enumerate(sections):
            if number:
                line = QFrame()
                line.setObjectName("fileline")
                line.setFixedHeight(1)
                col.addSpacing(6)
                col.addWidget(line)
                col.addSpacing(6)
            for name, glyph, fn, needs in section:
                btn = QPushButton("  "+name)
                btn.setObjectName("fileitem")
                btn.setIcon(icon(glyph, "#ffffff", 18))
                btn.setCursor(HAND)
                btn.clicked.connect(lambda _=False, f=fn: self.run(f))
                col.addWidget(btn)
                self.entries.append(btn)
                if needs:
                    self.needs_file.append(btn)
        col.addStretch()
        row.addWidget(side)
        body = QWidget()
        right = vbox(body, (40, 30, 40, 30), 12)
        top = hbox(gap=8)
        top.addWidget(label("Recent files", 24, INK, 600))
        top.addStretch()
        self.clear_button = QPushButton("Clear list")
        self.clear_button.setObjectName("link")
        self.clear_button.setCursor(HAND)
        self.clear_button.setToolTip("Remove every file from this list. The files themselves are kept.")
        self.clear_button.clicked.connect(self.clear)
        top.addWidget(self.clear_button)
        right.addLayout(top)
        self.hint = label("Click a file to open it. Right-click to remove it from the list. Your files stay on this computer.", 13, MUTED)
        right.addWidget(self.hint)
        from PySide6.QtWidgets import QListWidget
        self.recent = QListWidget()
        self.recent.setObjectName("recentfiles")
        self.recent.setIconSize(QSize(22, 22))
        self.recent.itemActivated.connect(self.open_recent)
        self.recent.itemClicked.connect(self.open_recent)
        self.recent.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self.recent_menu)
        right.addWidget(self.recent, 1)
        self.empty = label("No recent files yet. Choose Open or drop a PDF on the window.", 14, MUTED)
        right.addWidget(self.empty)
        row.addWidget(body, 1)

    def button(self, name):
        return next(b for b in self.entries if b.text().strip() == name)

    def refresh(self):
        from PySide6.QtWidgets import QListWidgetItem
        from pathlib import Path
        for btn in self.needs_file:
            btn.setEnabled(bool(self.win.doc))
        self.recent.clear()
        for entry in self.win.recent.entries:
            path = Path(entry["path"])
            item = QListWidgetItem(icon("FileText", theme.RED, 22), f"{path.name}\n{path.parent}")
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(str(path))
            self.recent.addItem(item)
        self.recent.setVisible(self.recent.count() > 0)
        self.clear_button.setVisible(self.recent.count() > 0)
        self.empty.setVisible(self.recent.count() == 0)

    def recent_menu(self, point):
        from PySide6.QtWidgets import QMenu
        item = self.recent.itemAt(point)
        if item is None:
            return
        menu = QMenu(self)
        menu.addAction(icon("FolderOpen"), "Open", lambda: self.open_recent(item))
        menu.addAction(icon("ExternalLink"), "Show in folder", lambda: self.show_in_folder(item))
        menu.addSeparator()
        menu.addAction(icon("X"), "Remove from list", lambda: self.forget(item))
        menu.exec(self.recent.viewport().mapToGlobal(point))
        menu.deleteLater()

    def show_in_folder(self, item):
        import subprocess
        from pathlib import Path
        path = Path(item.data(Qt.ItemDataRole.UserRole))
        if path.exists():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            self.win.notice("This file is no longer there. It may have been moved or deleted.")

    def forget(self, item):
        self.win.recent.forget(item.data(Qt.ItemDataRole.UserRole))
        self.refresh()

    def clear(self):
        self.win.recent.clear()
        self.refresh()

    def run(self, fn):
        self.win.hide_file_page()
        fn()

    def open_recent(self, item):
        from pathlib import Path
        self.win.hide_file_page()
        self.win.open_path(Path(item.data(Qt.ItemDataRole.UserRole)))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.win.hide_file_page()
        else:
            super().keyPressEvent(e)


FILE_STYLE = """
QWidget#filepage {background:#ffffff}
QWidget#fileside {background:#c52727}
QPushButton#fileback {color:#ffffff; background:transparent; border:0; text-align:left; padding:9px 12px; font-size:14px; font-weight:600; border-radius:6px}
QPushButton#fileitem {color:#ffffff; background:transparent; border:0; text-align:left; padding:8px 12px; font-size:14px; border-radius:6px}
QPushButton#fileback:hover, QPushButton#fileitem:hover, QPushButton#fileitem:focus, QPushButton#fileback:focus {background:#a51d1d}
QPushButton#fileitem:disabled {color:rgba(255,255,255,120)}
QFrame#fileline {background:#e05252}
QPushButton#link {border:0; background:transparent; color:#c62828; font-size:13px; padding:4px 8px}
QPushButton#link:hover {text-decoration:underline}
QListWidget#recentfiles {border:0; font-size:14px; outline:0}
QListWidget#recentfiles::item {padding:10px 8px; border-radius:8px; border-bottom:1px solid #ececec}
QListWidget#recentfiles::item:hover {background:#f5f5f5}
QListWidget#recentfiles::item:selected {background:#fbe3e3; color:#1f2328}
"""
