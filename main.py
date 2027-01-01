"""MH PDF Editor — local desktop entry point."""
import sys
import os
if __name__=="__main__" and sys.argv[1:2]==["--read-words"]:
    # A reading process: it needs none of the window.
    import reading
    sys.exit(reading.work(*sys.argv[2:]))
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import uuid

import pymupdf as pdf
from PySide6.QtCore import Qt,QPoint,QTimer,QEvent,QEventLoop,QSignalBlocker,QUrl
from PySide6.QtGui import QIcon,QKeySequence,QShortcut,QPixmap,QColor,QDesktopServices
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QFrame,QLabel,QListWidget,
    QListWidgetItem,QFileDialog,QScrollArea,QStackedWidget,QMessageBox,QInputDialog,
    QMenu,QSpinBox,QSizePolicy,QAbstractItemView,QDialog,QLineEdit,QProgressDialog,QTabBar,QPushButton)

from widgets import (ASSETS,STYLE,INK,MUTED,CENTER,HAND,icon,button,label,
                     hbox,vbox,rule,Home,SignatureDialog,load_image,png_bytes,ProtectDialog,ExportDialog)
from document import Document,raw_bytes,PasswordRequired,open_pdf,write_copy,write_text,add_image_page,page_range
from canvas import Canvas,TOOLS,Thumbnails,PLACED,GAP
from desktop_workflow import RecentFiles
from image_import import image_pages
from convert import FILTER,READABLE,OFFICE,WEB,Cancelled,to_pdf
from appdata import AppData,Recovery
from options import Options
import attachments
import fonts
import objects
import paragraphs
import pictures
import reading
import protection
import theme

APP = "MH PDF Editor"
MOBILE_URL = "https://harshkumar211008-cyber.github.io/MH-PDF-Editor/"
ANDROID_APK = "https://github.com/harshkumar211008-cyber/MH-PDF-Editor/releases/download/v6.36.5/MH-PDF-Editor-Android.apk"
VERSION = "6.36.5"
PDFS = "PDF documents (*.pdf)"
IMAGES = "Images (*.jpg *.jpeg *.png *.bmp *.webp *.tiff *.tif *.heic *.heif)"
IMAGE_EXTENSIONS = {".jpg",".jpeg",".png",".bmp",".webp",".tiff",".tif",".heic",".heif",".hif"}


def bar(height):
    widget = QWidget()
    widget.setObjectName("bar")
    widget.setFixedHeight(height)
    return widget


class DropTarget:
    """Takes files dropped from Explorer and hands their paths on."""
    def setup_drop(self,receive):
        self.receive = receive
        self.setAcceptDrops(True)

    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self,e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self,e):
        paths = [url.toLocalFile() for url in e.mimeData().urls() if url.isLocalFile()]
        if paths:
            e.acceptProposedAction()
            self.receive(paths)


class FileDrop(DropTarget,QListWidget):
    def __init__(self,receive):
        super().__init__()
        self.setup_drop(receive)


class DropNote(DropTarget,QLabel):
    def __init__(self,receive,text):
        super().__init__(text)
        self.setup_drop(receive)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignTop|Qt.AlignmentFlag.AlignLeft)
        self.setStyleSheet(f"color:{theme.color(MUTED)};font-size:13px;padding:4px")


from studio import Studio


class Session:
    """One open document and how it was being viewed."""
    def __init__(self,document,path):
        self.doc = document
        self.path = Path(path)
        self.key = uuid.uuid4().hex
        self.fit,self.scale = None,4/3      # 100%: one inch on paper is 96 points on the screen.
        self.scroll = None
        self.history = []
        self.backed_up = False
        self.signatures = self.checking = None      # What the signature check found, and the check while it runs.
        self.check_failed = self.signature_stale = False
        self.signed_digest = getattr(document.pdf, "signed_digest", None)
        self.signature_names,self.bar_closed = {},False
        self.stamp = self.file_stamp()
        self.autosaved = document.rev

    def file_stamp(self):
        try:
            info = self.path.stat() if self.path.is_absolute() else None
            return (info.st_mtime_ns,info.st_size) if info else None
        except OSError:
            return None


class Window(Studio,QMainWindow):
    def __init__(self,settings=None,data=None,sessions=None,recovery=None):
        super().__init__()
        testing = QApplication.instance().property('testMode')
        self.data = data or AppData(test_folder() if testing else None)
        self.settings = settings or self.data.settings
        self.recent = RecentFiles(self.settings,not testing)
        self.recovery = recovery or Recovery(self.data)
        self.writer = ThreadPoolExecutor(1)
        self.sessions = []
        self.current = None
        self.fit = None
        self.scale = 4/3
        self.moving = False
        self.text_style = {"family":"Helvetica","size":14,"bold":False,"italic":False,"color":[.08,.13,.23]}
        self.whole = str(self.settings.value("wholeParagraphs","1"))!="0"
        self.colors = {"Underline":"#195bde","Strike":"#ce313e","Oval":"#eb3343","Highlight":"#ffdf11","Draw":"#2059e9","Line":"#ed404b","Arrow":"#ed404b","Box":"#ed404b","Tick":"#14213b"}
        self.tick = {"mark":"Tick","size":14}
        self.widths = {}
        self.setWindowTitle(f'{APP} {VERSION}')
        self.setAcceptDrops(True)
        self.setMinimumSize(885,570)
        self.resize(1240,820)
        central = QWidget()
        self.setCentralWidget(central)
        root = vbox(central)
        root.addWidget(self.header())
        root.addWidget(rule())
        self.stack = QStackedWidget()
        root.addWidget(self.stack,1)
        self.home = Home(self)
        self.home_scroll = QScrollArea()
        self.home_scroll.setWidgetResizable(True)
        self.home_scroll.setWidget(self.home)
        self.home.setMinimumHeight(690)
        self.stack.addWidget(self.home_scroll)
        self.editor = QWidget()
        self.stack.addWidget(self.editor)
        from frame import FilePage,FILE_STYLE
        self.file_page = FilePage(self)
        self.file_page.setStyleSheet(theme.sheet(FILE_STYLE))
        self.stack.addWidget(self.file_page)
        workspace = vbox(self.editor)
        self.canvas = Canvas(self)
        self.cover = str(self.settings.value("pagesCover","0"))=="1"
        self.across = 2 if str(self.settings.value("pagesAcross","1"))=="2" else 1
        workspace.addWidget(self.ribbon())
        workspace.addWidget(rule())
        body = hbox()
        workspace.addLayout(body,1)
        self.side = self.sidebar()
        body.addWidget(self.side)
        self.replace_hint = label("",15,"#ffffff",600,True)
        self.replace_hint.setParent(self.side)
        self.replace_hint.setAlignment(CENTER)
        self.replace_hint.setWordWrap(True)
        self.replace_hint.setStyleSheet("background:rgba(198,40,40,225);color:white;border:2px dashed #f5cccc;border-radius:10px;font-size:15px;font-weight:600")
        self.replace_hint.hide()
        self.merge_hint = label("Drop to merge\nChoose pages",15,"#ffffff",600,True)
        self.merge_hint.setParent(self.side)
        self.merge_hint.setAlignment(CENTER)
        self.merge_hint.setWordWrap(True)
        self.merge_hint.setStyleSheet("background:#116552;color:white;border:2px dashed #a8efcf;border-radius:10px")
        self.merge_hint.hide()
        self.area = QScrollArea()
        self.area.setStyleSheet(f"QScrollArea {{background:{theme.color('#e6e6e6')};}}")
        self.area.setAlignment(CENTER)
        self.area.setWidget(self.canvas)
        self.canvas.setAutoFillBackground(False)
        self.area.viewport().setAutoFillBackground(False)
        body.addWidget(self.area,1)
        self.options = Options(self)
        self.area.verticalScrollBar().valueChanged.connect(self.track)
        self.swatch,self.widthbox = self.options.swatch,self.options.width_
        workspace.addWidget(rule())
        workspace.addWidget(self.bottom())
        self.refit = QTimer(self,singleShot=True,interval=90)
        self.refit.timeout.connect(self.refresh)
        self.message = QTimer(self,singleShot=True,interval=4500)
        self.message.timeout.connect(self.hint)
        self.autosaver = QTimer(self,interval=15000)
        self.autosaver.timeout.connect(self.autosave)
        self.autosaver.start()
        self.area.viewport().installEventFilter(self)
        self.shortcuts()
        self.tab("Home")
        for session in sessions or []:
            self.add_session(session)
        self.show_state()

    # The active document. Every tool reads these.

    @property
    def doc(self):
        return self.current.doc if self.current else None

    @property
    def path(self):
        return self.current.path if self.current else None

    @path.setter
    def path(self,value):
        self.current.path = Path(value)

    @property
    def history(self):
        return self.current.history if self.current else []

    def header(self):
        head = bar(60)
        row = hbox(head,(20,0,16,0),8)
        self.logo = QLabel()
        self.logo.setPixmap(QPixmap(str(ASSETS/"red-symbol.png")).scaledToHeight(40,Qt.TransformationMode.SmoothTransformation))
        self.logo.setAccessibleName(APP)
        row.addWidget(self.logo)
        art = ASSETS/("mh-logo-inverse.png" if theme.mode=="dark" else "mh-logo.png")
        url = QUrl.fromLocalFile(str(art)).toString()
        self.brand = QLabel(f'<img src="{url}" alt="MH PDF Editor" width="157" height="40">')
        self.brand.setAccessibleName(APP)
        self.logo.hide()
        row.addWidget(self.brand)
        row.addSpacing(6)
        row.addWidget(rule(True))
        self.home_button = button("","House",self.show_home,"Home")
        self.home_button.setCheckable(True)
        row.addWidget(self.home_button)
        self.files = QTabBar()
        self.files.setObjectName("files")
        self.files.setDrawBase(False)
        self.files.setExpanding(False)
        self.files.setUsesScrollButtons(True)
        self.files.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.files.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.files.setAccessibleName("Open documents")
        self.files.tabBarClicked.connect(self.pick_tab)
        self.files.currentChanged.connect(self.pick_tab)
        row.addWidget(self.files,1)
        self.filebar = QWidget()
        filebar = hbox(self.filebar,gap=6)
        self.search_box = QLineEdit()
        self.search_box.setObjectName("searchbox")
        self.search_box.setPlaceholderText("Find in this PDF")
        self.search_box.setAccessibleName("Find in this PDF")
        self.search_box.setToolTip("Type and press Enter to find text  (Ctrl+F)")
        self.search_box.addAction(icon("Search",size=16),QLineEdit.ActionPosition.LeadingPosition)
        self.search_box.setMinimumWidth(120)
        self.search_box.setMaximumWidth(220)
        self.search_box.returnPressed.connect(self.find_from_box)
        filebar.addWidget(self.search_box,1)
        filebar.addWidget(rule(True))
        self.undo = button("","Undo2",self.travel,"Undo  (Ctrl+Z)")
        self.redo = button("","Redo2",lambda:self.travel(True),"Redo  (Ctrl+Y)")
        filebar.addWidget(self.undo)
        filebar.addWidget(self.redo)
        filebar.addWidget(button("","Printer",self.print_pdf,"Print  (Ctrl+P)"))
        filebar.addWidget(rule(True))
        row.addWidget(self.filebar)
        row.addWidget(button("","FolderOpen",self.choose,"Open PDF  (Ctrl+O)"))
        row.addWidget(button("","Contrast",self.toggle_theme,"Dark mode: switch between light and dark colours"))
        self.file_menu_button = button("","Ellipsis",self.show_file_page,"File: new, open, recent files, print, help")
        row.addWidget(self.file_menu_button)
        self.savebar = QWidget()
        saving = hbox(self.savebar,gap=8)
        self.export_button = button("Convert","FileOutput",self.export,"Save as Word, Excel, pictures or text, or split","outline")
        saving.addWidget(self.export_button)
        self.save_button = button("Save","Save",self.save,"Save  (Ctrl+S)","primary")
        saving.addWidget(self.save_button)
        row.addWidget(self.savebar)
        return head

    def sidebar(self):
        panel = QFrame()
        panel.setObjectName("paper")
        panel.setFixedWidth(204)
        col = vbox(panel)
        row = hbox(margins=(6,8,6,6),gap=0)
        self.side_tabs = {}
        for name in ("Pages","Bookmarks","Files"):
            tab = QPushButton(name)
            tab.setObjectName("sidetab")
            tab.setCheckable(True)
            tab.setCursor(HAND)
            tab.clicked.connect(lambda _=False,key=name:self.side_tab(key))
            row.addWidget(tab)
            self.side_tabs[name] = tab
        self.count = self.side_tabs["Pages"]
        row.addStretch()
        col.addLayout(row)
        self.side_stack = QStackedWidget()
        col.addWidget(self.side_stack,1)
        page_view = QWidget()
        pages_col = vbox(page_view)
        self.side_stack.addWidget(page_view)
        self.pages = QListWidget()
        self.pages.setStyleSheet(f"background:{theme.color('#ffffff')};outline:0")
        self.pages.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.pages.setUniformItemSizes(True)
        self.pages.setMouseTracking(True)
        self.thumbs = Thumbnails(self)
        self.pages.setItemDelegate(self.thumbs)
        self.pages.currentRowChanged.connect(self.go)
        pages_col.addWidget(self.pages,1)
        pages_col.addWidget(rule())
        row = hbox(margins=(5,6,5,6))
        self.add = button("","Plus",self.add_menu,"Insert or extract pages",size=17)
        row.addWidget(self.add)
        self.pagebuttons = []
        for name,tip,fn in [
            ("ArrowUp","Move page up",lambda:self.change(lambda:self.doc.move(-1),True)),
            ("ArrowDown","Move page down",lambda:self.change(lambda:self.doc.move(1),True)),
            ("RotateCw","Rotate clockwise  (Ctrl+R)",self.rotate),
            ("Copy","Duplicate page",lambda:self.change(self.doc.duplicate,True)),
            ("Trash2","Delete page",self.delete_page)]:
            b = button("",name,fn,tip,size=17)
            row.addWidget(b)
            self.pagebuttons.append(b)
        pages_col.addLayout(row)
        marks = QWidget()
        marks_col = vbox(marks,(6,4,6,6),6)
        from PySide6.QtWidgets import QTreeWidget
        self.bookmark_list = QTreeWidget()
        self.bookmark_list.setHeaderHidden(True)
        self.bookmark_list.setObjectName("bookmarks")
        self.bookmark_list.setAccessibleName("Bookmarks")
        self.bookmark_list.itemClicked.connect(lambda item,_=0:self.go(item.data(0,Qt.ItemDataRole.UserRole)))
        self.bookmark_list.itemActivated.connect(lambda item,_=0:self.go(item.data(0,Qt.ItemDataRole.UserRole)))
        marks_col.addWidget(self.bookmark_list,1)
        self.no_bookmarks = label("This file has no bookmarks. Add them with Pages, Bookmarks.",13,MUTED,400,True)
        self.no_bookmarks.setWordWrap(True)
        marks_col.addWidget(self.no_bookmarks)
        marks_col.addStretch()
        self.side_stack.addWidget(marks)
        self.side_stack.addWidget(self.files_panel())
        self.side_tabs["Files"].setToolTip("Files attached to this PDF")
        self.side_tab("Pages")
        return panel

    def files_panel(self):
        """Files carried inside the PDF: open, save, add and remove them."""
        panel = QWidget()
        col = vbox(panel,(6,4,6,6),6)
        self.file_list = FileDrop(self.attach_paths)
        self.file_list.setObjectName("files")
        self.file_list.setAccessibleName("Attached files")
        self.file_list.setStyleSheet(f"background:{theme.color('#ffffff')};outline:0")
        self.file_list.setWordWrap(True)
        self.file_list.itemActivated.connect(lambda _item:self.open_attached())
        self.file_list.currentRowChanged.connect(lambda _row:self.file_choice())
        self.file_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_list.customContextMenuRequested.connect(self.file_menu_at)
        col.addWidget(self.file_list,1)
        self.no_files = DropNote(self.attach_paths,"No files are attached to this PDF.\n\nUse Add, or drop files here, to attach an invoice, a photo or a spreadsheet.")
        col.addWidget(self.no_files,1)
        row = hbox(gap=2)
        self.file_buttons = {}
        for name,glyph,tip,fn in [("Add","Plus","Attach a file to this PDF",self.attach_file),
                                  ("Open","ExternalLink","Open the chosen file  (double-click)",self.open_attached),
                                  ("Save","Download","Save a copy of the chosen file",self.save_attached),
                                  ("Remove","Trash2","Remove the chosen file from this PDF",self.remove_attached)]:
            b = button("",glyph,fn,tip,size=17)
            b.setAccessibleName(name)
            row.addWidget(b)
            self.file_buttons[name] = b
        row.addStretch()
        col.addLayout(row)
        return panel

    def side_tab(self,name):
        for key,tab in self.side_tabs.items():
            tab.setChecked(key==name)
        self.side_stack.setCurrentIndex(list(self.side_tabs).index(name))
        if name=="Bookmarks":
            self.show_bookmarks()
        if name=="Files":
            self.show_files()

    def show_bookmarks(self):
        """List the file's bookmarks as a tree; a click goes to the page."""
        from PySide6.QtWidgets import QTreeWidgetItem
        tree = self.bookmark_list
        tree.clear()
        parents = {0:tree.invisibleRootItem()}
        for entry in (self.doc.pdf.get_toc(simple=True) if self.doc else []):
            level,title,number = entry[:3]
            parent = parents.get(level-1) or parents[max(k for k in parents if k<level)]
            item = QTreeWidgetItem(parent,[title])
            item.setData(0,Qt.ItemDataRole.UserRole,max(0,number-1))
            item.setToolTip(0,f"{title}  (page {number})")
            parents[level] = item
            parents = {k:v for k,v in parents.items() if k<=level}
        tree.expandToDepth(0)
        shown = tree.topLevelItemCount()>0
        tree.setVisible(shown)
        self.no_bookmarks.setVisible(not shown)

    # Files attached to the PDF

    def attached(self):
        return attachments.listed(self.doc.pdf) if self.doc else []

    def show_files(self):
        """Count the attached files on the tab, and list them when the Files tab is shown."""
        files = self.attached()
        self.side_tabs["Files"].setText(f"Files ({len(files)})" if files else "Files")
        if self.side_stack.currentIndex()!=2:
            return
        listing = self.file_list
        row = max(0,listing.currentRow())
        with QSignalBlocker(listing):
            listing.clear()
            for item in files:
                where = "" if item.page is None else f"  ·  on page {item.page+1}"
                entry = QListWidgetItem(icon(self.file_glyph(item.name),theme.color(MUTED),18),
                                        f"{item.name}\n{attachments.size_text(item.size)}{where}")
                entry.setToolTip(item.description or item.name)
                listing.addItem(entry)
            if files:
                listing.setCurrentRow(min(row,len(files)-1))
        listing.setVisible(bool(files))
        self.no_files.setVisible(not files)
        self.file_buttons["Add"].setEnabled(bool(self.doc))
        self.file_choice()

    @staticmethod
    def file_glyph(name):
        suffix = Path(name).suffix.casefold()
        if suffix==".pdf":
            return "FileText"
        if suffix in IMAGE_EXTENSIONS:
            return "FileImage"
        if attachments.risky(name):
            return "FileCog"
        return "Files"

    def file_choice(self):
        chosen = self.chosen_file() is not None
        for name in ("Open","Save","Remove"):
            self.file_buttons[name].setEnabled(chosen)

    def chosen_file(self):
        files, row = self.attached(), self.file_list.currentRow()
        return files[row] if 0<=row<len(files) and self.file_list.isVisible() else None

    def file_menu_at(self,point):
        entry = self.file_list.itemAt(point)
        if entry is None:
            return
        self.file_list.setCurrentItem(entry)
        menu = QMenu(self)
        menu.addAction(icon("ExternalLink"),"Open",self.open_attached)
        menu.addAction(icon("Download"),"Save a copy…",self.save_attached)
        menu.addSeparator()
        menu.addAction(icon("Trash2"),"Remove from this PDF",self.remove_attached)
        menu.exec(self.file_list.viewport().mapToGlobal(point))

    def attach_file(self):
        if not self.doc:
            return
        paths = QFileDialog.getOpenFileNames(self,"Attach files to this PDF")[0]
        if paths:
            self.attach_paths(paths)

    def attach_paths(self,paths):
        if not self.doc:
            return
        try:
            loaded = [(Path(path).name,Path(path).read_bytes()) for path in paths if Path(path).is_file()]
        except OSError as exc:
            self.error(exc)
            return
        if not loaded:
            return
        if self.change(lambda:[attachments.add(self.doc.pdf,name,data) for name,data in loaded]):
            self.side_tab("Files")
            self.file_list.setCurrentRow(self.file_list.count()-1)
            what = loaded[0][0] if len(loaded)==1 else f"{len(loaded)} files"
            self.notice(f"Attached {what}. Save to keep it in the PDF.")

    def open_attached(self):
        item = self.chosen_file()
        if item is None:
            return
        try:
            data = attachments.content(self.doc.pdf,item)
            if Path(item.name).suffix.casefold()==".pdf":
                doc = pdf.open(stream=data,filetype="pdf")
                if doc.needs_pass:
                    doc.close()
                    raise ValueError("This attached PDF has a password. Save a copy, then open it.")
                self.start(doc,self.free_name(Path(item.name).stem),True)
                self.notice(f"Opened {item.name} from the attached files. Save it to keep a copy.")
                return
            if attachments.risky(item.name):
                self.notice(f"For safety, programs and scripts are not opened from a PDF. If you trust {item.name}, use Save a copy.")
                return
            folder = self.data.root/"Temp"/"Attached"/uuid.uuid4().hex[:8]
            folder.mkdir(parents=True,exist_ok=True)
            target = folder/item.name
            target.write_bytes(data)
            self.launch(target)
        except Exception as exc:
            self.error(exc)

    def launch(self,path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def save_attached(self):
        item = self.chosen_file()
        if item is None:
            return
        target = QFileDialog.getSaveFileName(self,"Save a copy of the attached file",item.name)[0]
        if not target:
            return
        try:
            Path(target).write_bytes(attachments.content(self.doc.pdf,item))
            self.notice(f"Saved {Path(target).name}.")
        except Exception as exc:
            self.error(exc)

    def remove_attached(self):
        item = self.chosen_file()
        if item is None:
            return
        buttons = QMessageBox.StandardButton
        if QMessageBox.question(self,"Remove attached file",f"Remove {item.name} from this PDF?\n\nCtrl+Z brings it back.",
                                buttons.Yes|buttons.No,buttons.Yes)!=buttons.Yes:
            return
        if self.change(lambda:attachments.remove(self.doc.pdf,item)):
            self.notice(f"Removed {item.name}. Save to make it final.")

    def add_menu(self):
        menu = QMenu(self)
        for name,title,fn in [
            ("FilePlus2","Insert blank page",lambda:self.change(self.doc.insert_blank,True)),
            ("Files","Insert pages from other files…",self.merge),
            ("ScanLine","Insert pages from photos…",self.scan_photos),
            ("FileOutput","Extract pages…",self.extract)]:
            menu.addAction(icon(name),title,fn)
        menu.exec(self.add.mapToGlobal(self.add.rect().bottomLeft()))
        menu.deleteLater()

    def bottom(self):
        widget = bar(44)
        row = hbox(widget,(12,0,12,0),5)
        self.prev = button("","ChevronLeft",lambda:self.step(-1),"Previous page  (Page Up)")
        row.addWidget(self.prev)
        self.number = QSpinBox()
        self.number.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.number.setAlignment(CENTER)
        self.number.setFixedWidth(56)
        self.number.setKeyboardTracking(False)
        self.number.valueChanged.connect(lambda n:self.go(n-1))
        row.addWidget(self.number)
        self.total = label("",13,MUTED)
        row.addWidget(self.total)
        self.next = button("","ChevronRight",lambda:self.step(1),"Next page  (Page Down)")
        row.addWidget(self.next)
        row.addWidget(rule(True))
        row.addSpacing(9)
        self.status = label("",13,MUTED)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        row.addWidget(self.status,1)
        row.addWidget(button("","MessageSquareText",self.messages,"Recent messages"))
        row.addWidget(button("","Minus",lambda:self.zoom_step(False),"Zoom out  (Ctrl+−)"))
        from PySide6.QtWidgets import QSlider
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("zoom")
        self.slider.setRange(self.slider_value(10),self.slider_value(800))
        self.slider.setValue(self.slider_value(100))
        self.slider.setFixedWidth(120)
        self.slider.setAccessibleName("Zoom")
        self.slider.setToolTip("Drag to zoom")
        self.slider.setCursor(HAND)
        self.slider.valueChanged.connect(self.slide)
        row.addWidget(self.slider)
        self.percent = button("100%",None,self.zoom_menu,"Zoom level.  Ctrl+1 is 100%")
        self.percent.setIcon(icon("ChevronDown",size=15))
        self.percent.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.percent.setFixedWidth(84)
        row.addWidget(self.percent)
        row.addWidget(button("","Plus",lambda:self.zoom_step(True),"Zoom in  (Ctrl++)"))
        row.addWidget(rule(True))
        row.addWidget(button("","Maximize",lambda:self.fit_to("page"),"Fit page  (Ctrl+0)"))
        row.addWidget(button("","Maximize2",lambda:self.fit_to("width"),"Fit width"))
        return widget

    def shortcuts(self):
        for key, fn in [("Ctrl+O",self.choose),("Ctrl+N",self.blank),("Ctrl+Shift+N",self.create_document),("Ctrl+S",self.save),
                        ("Ctrl+Shift+S",self.save_as),("Ctrl+W",self.close_file),
                        ("Ctrl+Z",self.travel),("Ctrl+Y",lambda:self.travel(True)),
                        ("Ctrl+Shift+Z",lambda:self.travel(True)),("Ctrl+R",self.rotate),
                        ("PgDown",lambda:self.step(1)),("PgUp",lambda:self.step(-1)),
                        ("Ctrl++",lambda:self.zoom_step(True)),("Ctrl+=",lambda:self.zoom_step(True)),("Ctrl+1",lambda:self.zoom(1,reset=True)),
                        ("Ctrl+-",lambda:self.zoom_step(False)),("Ctrl+0",lambda:self.fit_to("page")),
                        ("Ctrl+K",self.tool_search),("Ctrl+F1",lambda:self.ribbon_bar.fold(not self.ribbon_bar.folded)),("Ctrl+Shift+P",self.tool_search),("Ctrl+F",self.show_find),("Ctrl+Shift+F",self.advanced_search),("Ctrl+H",self.show_replace),("Ctrl+P",self.print_pdf),
                        ("Ctrl+Shift+Up",lambda:self.shift_page(-1)),("Ctrl+Shift+Down",lambda:self.shift_page(1)),
                        ("F11",lambda:self.showNormal() if self.isFullScreen() else self.showFullScreen()),
                        ("Esc",self.escape_tool),("F1",self.help)]:
            s = QShortcut(QKeySequence(key),self)
            s.activated.connect(lambda k=key,f=fn:f() if self.doc or k in ("Ctrl+O","Ctrl+N","Ctrl+Shift+N","Ctrl+K","Ctrl+Shift+P","Ctrl+Shift+F","F1","F11") else None)

    def shift_page(self,delta):
        if 0 <= self.doc.index + delta < len(self.doc.pdf):
            self.change(lambda:self.doc.move(delta),True)

    def select(self,mode,data=None,wide=None):
        """Choose a tool. With data, that picture is placed instead of asking for one, wide points across."""
        canvas = self.canvas
        canvas.wide = wide
        if not canvas.finish_text():
            mode = canvas.tool
        old = canvas.tool
        if mode in PLACED:
            try:
                if data:
                    pass
                elif mode=="Image":
                    path = QFileDialog.getOpenFileName(self,"Insert picture","",IMAGES)[0]
                    data = load_image(path) if path else None
                else:
                    if mode=="Sign":
                        dialog = SignatureDialog(self,self.data.root/"Signatures")
                    else:
                        from stamps import StampDialog
                        dialog = StampDialog(self,self.settings)
                    data = dialog.result_data if dialog.exec() else None
                    canvas.small = getattr(dialog,"initials",False)
                    dialog.deleteLater()
                if data:
                    canvas.data = data
                    canvas.overlay = QPixmap()
                    canvas.overlay.loadFromData(data)
                else:
                    mode = "Hand" if old in PLACED else old
            except Exception as exc:
                self.error(exc)
                mode = "Hand"
        if mode not in PLACED:
            canvas.data = None
            canvas.overlay = QPixmap()
        canvas.tool = mode
        if mode!="Hand":
            canvas.selected = canvas.words = None
        self.ribbon_bar.mark(mode)
        self.hint()
        canvas.reset()
        self.show_options()

    def show_options(self):
        if hasattr(self,"options"):
            self.options.refresh()

    def hint(self):
        self.message.stop()
        typing = self.canvas.editing and self.canvas.editing["mode"]!="field"
        self.status.setText("Type on the page. Click outside the text or press Esc when you are done." if typing else TOOLS[self.canvas.tool][1])
        self.status.setToolTip(self.status.text())

    def notice(self,text):
        if self.current:
            self.current.history = (self.current.history+[text])[-60:]
        self.status.setText(text)
        self.status.setToolTip(text)
        self.message.start(max(4500,len(text)*75))

    def error(self,exc):
        QMessageBox.warning(self,APP,str(exc) or "This operation could not be completed.")

    def change(self,fn,structure=False):
        # Typed text is applied first, so the edits stay in the order they were made.
        if not self.canvas.finish_text():
            return False
        try:
            self.doc.change(fn)
        except Exception as exc:
            self.sync(True,stay=True)
            self.error(exc)
            return False
        self.sync(structure)
        return True

    # Items and text on the page

    def add_item(self,index,meta,box,image=None,keep=False):
        made = []
        if self.change(lambda:made.append(objects.add(self.doc.pdf,self.doc.pdf[index],meta,box,image))) and not keep:
            self.select("Hand")
            self.canvas.choose(index,made[0])

    def place_picture(self,index,box):
        self.add_item(index,{"kind":self.canvas.tool},box,self.canvas.data)

    def new_text(self,index,point):
        if self.canvas.tool!="Text":
            self.select("Hand")
        size = self.text_style["size"]
        box = pdf.Rect(point.x(),point.y()-size*.62,point.x()+30,point.y()+size*.63)
        self.canvas.begin_text("new",index,box,self.text_style)

    def table(self,index=None,item=None):
        from grid_editor import Grid
        if not self.doc or not self.canvas.finish_text():
            return
        index = self.doc.index if index is None else index
        dialog = Grid(self,item[2] if item else None)
        if not dialog.exec():
            return
        meta = dialog.values()
        if item:
            if self.change(lambda:objects.place(self.doc.pdf,self.doc.pdf[index],item[0],item[1],meta)):
                self.canvas.choose(index,item[0])
        else:
            rect = self.doc.pdf[index].rect
            w = rect.width*.8
            h = min(rect.height*.8,sum(meta["heights"]))
            self.add_item(index,meta,(rect.width*.1,rect.height*.1,rect.width*.1+w,rect.height*.1+h))
        self.notice("Double-click the table to edit its cells. Drag a corner to resize.")

    def edit_selected(self):
        item = self.canvas.selected_item()
        if item and (item[2] or {}).get("kind")=="Text":
            self.canvas.edit_item(self.canvas.selected[0],item)

    def delete_item(self):
        item = self.canvas.selected_item()
        if item:
            index = self.canvas.selected[0]
            if self.change(lambda:objects.remove(self.doc.pdf,self.doc.pdf[index],item[0])):
                self.canvas.choose()
                self.notice("Deleted. Press Ctrl+Z to undo.")

    def spread_item(self):
        """Copy the selected item to the same place on other pages."""
        from studio import Sheet
        item = self.canvas.selected_item()
        if not item or not item[2]:
            return
        index = self.canvas.selected[0]
        sheet = Sheet(self,"Put on more pages","The item goes in the same place on each page you list.")
        sheet.pages()
        sheet.finish("Add to pages")
        try:
            if sheet.exec():
                self.spread_to(index,item[0],sheet.selection)
        finally:
            sheet.deleteLater()

    def spread_to(self,index,xref,pages):
        made = []
        def copy():
            made.append(objects.spread(self.doc.pdf,index,xref,pages,uuid.uuid4().hex[:12]))
        if self.change(copy,True) and made:
            self.canvas.choose(index,xref)
            self.notice(f"Added to {made[0]} more page{'s' if made[0]!=1 else ''}. Right-click one to delete them all.")

    def delete_set(self):
        item = self.canvas.selected_item()
        group = (item[2] or {}).get("set") if item else None
        if group:
            made = []
            if self.change(lambda:made.append(objects.remove_set(self.doc.pdf,group)),True):
                self.canvas.choose()
                self.notice(f"Deleted {made[0]} items. Press Ctrl+Z to undo.")

    def duplicate_item(self):
        item = self.canvas.selected_item()
        if item and item[2]:
            index = self.canvas.selected[0]
            made = []
            box = item[1]+(14,14,14,14)
            def copy():
                page = self.doc.pdf[index]
                made.append(objects.copy_to(self.doc.pdf,page,item[0],page,box))
            if self.change(copy):
                self.canvas.choose(index,made[0])

    def apply_text(self,state,text):
        """Save text typed on the page. False means it could not be applied."""
        doc,index,mode,meta = self.doc,state["index"],state["mode"],state["meta"]
        if mode=="field":
            return text==state["text"] or self.set_field(state["xref"],text,index)
        if mode=="span":
            return self.apply_span(state,text)
        if mode=="para":
            return self.apply_paragraph(state,text)
        if mode=="new":
            if not text.strip():
                return True
            meta = {**meta,"kind":"Text","text":text.rstrip()}
            made = []
            def add():
                page = doc.pdf[index]
                box,wide = state["box"],page.rect.width-state["box"].x0-8
                width,height = objects.measure(meta)
                if width>wide:
                    meta["wrap"] = True
                    width,height = objects.measure(meta,max(wide,40))
                made.append(objects.add(doc.pdf,page,meta,(box.x0,box.y0,box.x0+width,box.y0+height)))
            if not self.change(add):
                return False
            self.canvas.selected = index,made[0]
            return True
        xref = state["xref"]
        if not text.strip():
            return self.change(lambda:objects.remove(doc.pdf,doc.pdf[index],xref))
        old = objects.read(doc.pdf,xref)
        new = {**meta,"text":text.rstrip()}
        room = doc.pdf[index].rect.width-state["box"].x0-8
        if not new.get("wrap") and room>40 and objects.measure(new)[0]>room:
            box = state["box"]
            new["wrap"] = True
            state["box"] = pdf.Rect(box.x0,box.y0,box.x0+room,box.y0+objects.measure(new,room)[1])
        if new!=old and not self.change(lambda:objects.place(doc.pdf,doc.pdf[index],xref,state["box"],new)):
            return False
        self.canvas.selected = index,xref
        return True

    def set_whole(self,on):
        """Edit whole paragraphs, or one line at a time."""
        self.whole = bool(on)
        self.settings.setValue("wholeParagraphs","1" if on else "0")
        for info in self.canvas.info.values():
            info["spans"] = None
        self.canvas.over = None
        self.canvas.update()

    def edit_scan_lines(self):
        from PySide6.QtWidgets import QCheckBox, QPlainTextEdit, QVBoxLayout, QDialogButtonBox
        state = self.canvas.editing
        if not state or not state.get("scan"):
            return
        index = state["index"]
        rows = paragraphs.scan_neighbors(self.doc.pdf[index], state["item"])
        if len(rows) < 2:
            self.notice("No aligned line below this one. Click the first line of a paragraph.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit scanned lines")
        dialog.resize(560, 380)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Lines to include, starting with the one you clicked"))
        count = QSpinBox()
        count.setRange(2, len(rows))
        count.setToolTip("Choose the line count before typing. Centered paragraphs wrap to the original width of each row. Undo typing to change the count.")
        layout.addWidget(count)
        wrap = QCheckBox("Wrap paragraph across the selected lines")
        layout.addWidget(wrap)
        editor = QPlainTextEdit()
        editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(editor)
        status = QLabel()
        status.setWordWrap(True)
        layout.addWidget(status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Apply")
        layout.addWidget(buttons)
        draft = self.canvas.editor.toPlainText()

        def load_rows():
            editor.setPlainText("\n".join([draft]+[r["text"] for r in rows[1:count.value()]]))
            editor.document().setModified(False)
            status.setText("Check the selected lines before typing. Apply changes them together.")

        def apply():
            selected = rows[:count.value()]
            try:
                page = self.doc.pdf[index]
                lines = paragraphs.scan_layout(page, selected, editor.toPlainText(), wrap.isChecked())
                if lines != [r["text"] for r in selected]:
                    self.doc.change(lambda: paragraphs.rewrite_rows(self.doc.pdf[index], selected, lines))
            except Exception as exc:
                status.setText(str(exc))
                return
            dialog.accept()

        count.valueChanged.connect(load_rows)
        def modified(changed):
            count.setEnabled(not changed)
            if changed:
                status.setText("Undo your typing to change the line count.")
        editor.modificationChanged.connect(modified)
        buttons.accepted.connect(apply)
        buttons.rejected.connect(dialog.reject)
        load_rows()
        editor.setFocus()
        if dialog.exec():
            self.canvas.cancel_text()
            self.sync()
            self.show_options()
            self.notice("Scan lines applied. Undo restores the whole edit. Use Redact for private text.")
        elif self.canvas.editor:
            self.canvas.editor.setFocus()

    def edit_paragraph(self,index,item,point=None):
        if not item["scan"] and paragraphs.unreadable(item):
            QMessageBox.information(self,"Edit text",paragraphs.UNREADABLE)
            return
        style,look = item["chars"][0]["style"],None
        color = style["color"]
        if item["scan"]:
            try:
                look = paragraphs.scan_look(self.doc.pdf[index],item)
                color = look["styles"][0]["color"]
            except ValueError as exc:
                self.notice(str(exc))
                return
        meta = {"family":"Original","size":round(item["lines"][0]["size"],2),"bold":bool(style["flags"]&16),"italic":bool(style["flags"]&2),
                "color":[(color>>shift&255)/255 for shift in (16,8,0)],"wrap":len(item["lines"])>1}
        caret = len(item["text"])
        if point is not None:
            # Put the cursor where the text was clicked.
            line = min(range(len(item["lines"])),key=lambda n:abs(item["lines"][n]["y"]-meta["size"]*.3-point.y()))
            chars = item["lines"][line]["chars"]
            caret = item["starts"][line]+sum((c["x0"]+c["x1"])/2<point.x() for c in chars)
        self.canvas.begin_text("para",index,item["display"],meta,item["text"],item=item,before=dict(meta),scan=item["scan"],print=look,
                               look=fonts.screen_family(style["font"]),caret=caret)
        doubtful = paragraphs.unsure(look) if look else set()
        if look:
            self.canvas.editing["unsure"] = doubtful
            self.canvas.veil()
        if doubtful:
            self.notice("Words with a wavy red line may have been read wrongly. Compare them with the picture and retype them if needed.")
        elif look and look["score"]>.45:
            self.notice("These words may have been read wrongly from the picture. Check the whole line after you change it.")

    def apply_paragraph(self,state,text):
        item,index,meta,before = state["item"],state["index"],state["meta"],state["before"]
        change = {} if item["scan"] else paragraphs.changes(meta,before)
        if state.get("rich"):
            change["rich"] = state["rich"]
        if item["scan"]:
            item["marks"] = state.get("marks")
        if text.rstrip()==item["text"].rstrip() and not change:
            return True
        made = []
        if not self.change(lambda:made.append(paragraphs.rewrite(self.doc.pdf,self.doc.pdf[index],item,text,change))):
            return False
        self.tell_font(item,made[0] or "family" in change,text)
        return True

    def tell_font(self,item,exact,text):
        if item["scan"]:
            self.notice("The scan was changed. The old words are covered, not removed. Use Redact for private information.")
        elif not text.strip():
            self.notice("Text deleted. Press Ctrl+Z to undo.")
        elif exact:
            self.notice("Text updated in the original font.")
        else:
            name = item["chars"][0]["style"]["font"].split("+")[-1]
            self.notice(f"The PDF’s font ({name}) doesn’t have every letter you typed. The closest font was used where needed.")

    def read_at(self, index, point):
        """Double-click a photo to read it and open the clicked line, if found."""
        page = self.doc.pdf[index]
        spot = pdf.Point(point.x(), point.y())
        if not any(box.contains(spot) for box in reading.photo_regions(page)):
            return
        answer = QMessageBox.StandardButton
        if QMessageBox.question(self, APP, "Read the words in this picture so you can edit them?",
                                answer.Yes | answer.No, answer.Yes) != answer.Yes:
            return
        self.read_and_edit(index, point, pictures.at(page, spot.x, spot.y))

    def read_and_edit(self, index, point, picture=None):
        before = self.doc.pdf[index].rotation
        ok = self.read_area(index, picture["box"], "picture") if picture else self.read_area(index)
        if ok and self.doc.pdf[index].rotation == before:
            span = self.canvas.find_span(index, point)
            if span and span.get("scan"):
                self.edit_span(index, span, point)

    def scan_help(self,index,point=None):
        """Offer to read a page that is a picture, such as a scan, even when something was typed on it."""
        page = self.doc.pdf[index]
        whole = page.rect
        clicked = point
        point = None if point is None else pdf.Point(point.x(),point.y())
        if page.get_text().strip():
            covered = [p["box"] for p in pictures.listing(page) if (p["box"]&whole).get_area()>whole.get_area()*.85]
            if not covered or point is not None and not any(b.contains(point) for b in covered) or reading.has_words(page,whole):
                return False
        elif not (page.get_images() or page.get_drawings()):
            return False
        opts = QMessageBox.StandardButton
        if QMessageBox.question(self,APP,"This page is a picture, so its words must be read before you can change them. Read the words on this page now?",
                                opts.Yes|opts.No,opts.Yes)==opts.Yes:
            if clicked is None:
                self.read_scan(index)
            else:
                self.read_and_edit(index, clicked)
        return True

    def read_words(self,jobs,language="hin+eng",upright=False):
        """Read pictures in other processes while the window keeps working: {key: layer}, or None when cancelled.
        With upright, whole pages lying sideways or upside down are read the right way up."""
        readers = reading.Readers(jobs,language,upright=upright)
        progress = QProgressDialog("Reading the words. Identical scans are read once per batch…","Cancel",0,0 if len(jobs)==1 else len(jobs),self)
        progress.setWindowTitle("Reading the words")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)
        progress.setAutoReset(False)
        progress.setAutoClose(False)
        results,trouble = {},[]
        loop = QEventLoop()
        timer = QTimer(interval=60)
        def tick():
            try:
                results.update(readers.poll())
            except ValueError as error:
                trouble.append(error)
            if len(jobs)>1:
                progress.setValue(len(results))
                progress.setLabelText(f"Reading the words: {len(results)} of {len(jobs)} pages done…")
            if trouble or readers.done or progress.wasCanceled():
                loop.quit()
        timer.timeout.connect(tick)
        timer.start()
        loop.exec()
        timer.stop()
        cancelled = progress.wasCanceled() and not readers.done
        readers.stop()
        progress.close()
        progress.deleteLater()
        if trouble:
            self.error(str(trouble[0]))
            return None
        return None if cancelled else results

    def read_area(self,index,area=None,what="page"):
        """Read the words in a whole page or in one picture on it, then let them be changed."""
        try:
            page = self.doc.pdf[index]
            mixed = bool(page.get_text().strip())
            if mixed:
                regions = [area] if area is not None else reading.photo_regions(page)
                if not regions:
                    self.notice("No unread picture found here. Click recognized words to edit them.")
                    return False
                data,area,dpi = reading.mixed_picture(page,regions)
            else:
                data,area,dpi = reading.picture(page,area)
        except ValueError as error:
            self.error(str(error))
            return
        whole = what=="page" and not mixed
        layers = self.read_words([(index,data,dpi)],upright=whole)
        if layers is None:
            self.notice("Reading was cancelled. Nothing changed.")
            return
        before = self.doc.pdf[index].rotation
        def read():
            if not reading.place(self.doc.pdf[index],layers[index],area):
                raise ValueError(f"No words were found in this {what}.")
        if self.change(read,whole):
            self.select("Edit")
            if self.doc.pdf[index].rotation!=before:
                self.notice("This page was lying on its side, so it was turned upright. Click a line to change it. Ctrl+Z turns it back.")
            else:
                self.notice("Ready. Click a line to change it, and check it for recognition mistakes.")
            return True

    def read_scan(self,index):
        self.read_area(index)

    def read_picture(self,index,picture):
        self.read_area(index,picture["box"],"picture")

    def picture_menu(self,index,picture,pos):
        """Choices for a picture that is already part of the page."""
        menu = QMenu(self)
        if not reading.has_words(self.doc.pdf[index],picture["box"]):
            menu.addAction(icon("ScanText"),"Read the words in it",lambda:self.read_picture(index,picture))
            menu.addSeparator()
        for text,glyph,action in (("Replace picture…","ImagePlus",self.replace_picture),("Move or resize","MousePointer2",self.lift_picture),
                                  ("Save picture as…","Save",self.save_picture),("Delete picture","Trash2",self.delete_picture)):
            menu.addAction(icon(glyph),text,lambda _=False,a=action:a(index,picture))
        menu.popup(pos)
        menu.aboutToHide.connect(menu.deleteLater)

    def replace_picture(self,index,picture,path=None):
        path = path or QFileDialog.getOpenFileName(self,"Replace picture","",IMAGES)[0]
        if path:
            data = load_image(path)
            if self.change(lambda:pictures.replace(self.doc.pdf[index],picture,data)):
                self.notice("Picture replaced. Press Ctrl+Z to undo.")

    def delete_picture(self,index,picture):
        if self.change(lambda:pictures.remove(self.doc.pdf[index],picture)):
            self.notice("Picture deleted. Press Ctrl+Z to undo.")

    def lift_picture(self,index,picture):
        """Turn a picture of the page into an item that can be moved and resized."""
        made = []
        def run():
            if not picture["upright"]:
                raise ValueError("This picture is turned or mirrored. Rotate the page until it is upright, then try again.")
            data = pictures.image_bytes(self.doc.pdf,picture)[0]
            pictures.remove(self.doc.pdf[index],picture)
            made.append(objects.add(self.doc.pdf,self.doc.pdf[index],{"kind":"Image"},picture["box"],data))
        if self.change(run):
            self.select("Hand")
            self.canvas.choose(index,made[0])
            self.notice("Drag the picture to move it, or drag a corner to resize it.")

    def save_picture(self,index,picture):
        try:
            data,kind = pictures.image_bytes(self.doc.pdf,picture)
            path = QFileDialog.getSaveFileName(self,"Save picture",f"picture.{kind}",f"Picture (*.{kind})")[0]
            if path:
                Path(path).write_bytes(data)
                self.notice("Picture saved.")
        except Exception as exc:
            self.error(exc)

    def show_replace(self):
        self.show_find()
        self.find.show_replace(True)

    def edit_span(self,index,span,point=None):
        if "lines" in span:
            return self.edit_paragraph(index,span,point)
        color = span["color"]
        meta = {"family":"Original","size":round(span["size"],2),"bold":bool(span["flags"]&16),"italic":bool(span["flags"]&2),
                "color":[(color>>shift&255)/255 for shift in (16,8,0)]}
        self.canvas.begin_text("span",index,span["display"],meta,span["text"],span=span,before=dict(meta),look=fonts.screen_family(span["font"]))

    def apply_span(self,state,text):
        span,meta = state["span"],state["meta"]
        if text==span["text"] and meta==state["before"]:
            return True
        return self.write_span(state["index"],span,text,meta)

    def move_span(self,index,span,offset):
        if "lines" in span:
            made = []
            if self.change(lambda:made.append(paragraphs.move(self.doc.pdf,self.doc.pdf[index],span,*offset))):
                self.tell_font(span,made[0],span["text"])
            return
        color = span["color"]
        meta = {"family":"Original","size":span["size"],"bold":bool(span["flags"]&16),"italic":bool(span["flags"]&2),
                "color":[(color>>shift&255)/255 for shift in (16,8,0)]}
        self.write_span(index,span,span["text"],meta,offset)

    def write_span(self,index,span,text,meta,offset=(0,0)):
        """Replace page text, keeping the original font whenever it has the needed letters."""
        family,data = meta["family"],None
        original = family=="Original"
        shaped = any("\u0590"<=c<="\u109f" for c in text)
        page = self.doc.pdf[index]
        if original:
            styled = meta["bold"]!=bool(span["flags"]&16) or meta["italic"]!=bool(span["flags"]&2)
            if text.strip() and not shaped:
                name = span["font"]
                if styled:
                    name = fonts.variant(name,meta["bold"],meta["italic"])
                data = fonts.matching(self.doc.pdf,page,name,text)
            low = span["font"].lower()
            family = "Courier" if span["flags"]&8 or "cour" in low else "Times" if span["flags"]&4 or "times" in low else "Helvetica"
        done = self.change(lambda:write_text(self.doc.pdf[index],None,span,text,meta["size"],family,meta["bold"],
                                            meta["italic"],tuple(meta["color"]),offset,data))
        if done and original and text.strip():
            standard = fonts.plain(span["font"]) in fonts.STANDARD
            if data or standard:
                self.notice("Text updated in the original font.")
            else:
                self.notice(f"The PDF’s font ({span['font'].split('+')[-1]}) doesn’t include every letter you typed and isn’t installed. The closest standard font was used.")
        return done

    def set_field(self,xref,value,index):
        def update():
            page = self.doc.pdf[index]     # The field is only valid while its page is held.
            field = page.load_widget(xref)
            field.field_value = value
            field.update()
        done = self.change(update)
        # The same field can appear on several pages.
        self.thumbs.cache.clear()
        self.canvas.invalidate()
        return done

    def open_link(self,link):
        if link["kind"]==pdf.LINK_GOTO:
            self.go(link["page"])
        elif link["kind"]==pdf.LINK_URI:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            url = QUrl(link["uri"])
            if url.scheme().lower() not in ("http","https","mailto"):
                self.notice("This type of link isn’t opened for safety.")
                return
            buttons = QMessageBox.StandardButton
            if QMessageBox.question(self,"Open link","Open this link outside the editor?\n\n"+url.toString(),
                                    buttons.Yes|buttons.No,buttons.No)==buttons.Yes:
                QDesktopServices.openUrl(url)
        else:
            self.notice("This link points to another file, so it isn’t opened.")

    def copy_selection(self):
        text = self.canvas.picked_text()
        if not text:
            item = self.canvas.selected_item()
            text = (item[2] or {}).get("text","") if item else ""
        if text:
            QApplication.clipboard().setText(text)
            self.notice("Text copied.")

    def mark_selection(self,mode):
        if not self.canvas.words:
            return
        index,lines = self.canvas.words[0],self.canvas.picked_lines()
        color = QColor(self.colors[mode]).getRgbF()[:3]
        if self.change(lambda:objects.mark_text(self.doc.pdf[index],mode,lines,color)):
            self.canvas.choose()

    # Links

    def new_link(self,index,boxes,words=""):
        from links import LinkDialog,add
        dialog = LinkDialog(self,words=words)
        done,target,line = dialog.exec(),dialog.target,dialog.line.isChecked()
        dialog.deleteLater()
        if not done:
            return
        def run():
            add(self.doc.pdf,index,boxes,target)
            if line:
                objects.mark_text(self.doc.pdf[index],"Underline",boxes,QColor("#195bde").getRgbF()[:3])
        if self.change(run):
            self.canvas.choose()
            self.notice("Link added. Click it with Select to open it, or right-click it to change it.")

    def link_selection(self):
        if self.canvas.words:
            self.new_link(self.canvas.words[0],self.canvas.picked_lines(),self.canvas.picked_text())

    def edit_link(self,index,link):
        from links import LinkDialog,add,remove
        if link["kind"] not in (pdf.LINK_URI,pdf.LINK_GOTO):
            self.notice("This link points to another file. Right-click it to remove it.")
            return
        dialog = LinkDialog(self,link)
        done,target = dialog.exec(),dialog.target
        dialog.deleteLater()
        if not done:
            return
        def run():
            page = self.doc.pdf[index]
            box = pdf.Rect(link["from"])
            remove(page,link["xref"])
            if target is not None:
                add(self.doc.pdf,index,[box],target)
        if self.change(run):
            self.notice("Link removed." if target is None else "Link changed.")

    def copy_address(self,link):
        QApplication.clipboard().setText(link["uri"].removeprefix("mailto:"))
        self.notice("Address copied.")

    def remove_link(self,index,link):
        from links import remove
        if self.change(lambda:remove(self.doc.pdf[index],link["xref"])):
            self.notice("Link removed. Press Ctrl+Z to undo.")

    def paste(self):
        content = QApplication.clipboard().mimeData()
        index = self.doc.index
        W,H = self.doc.page.rect.width,self.doc.page.rect.height
        if content.hasImage():
            image = QApplication.clipboard().image()
            if image.isNull():
                return
            scale = min(.6*W/image.width(),.6*H/image.height(),.75)
            w,h = image.width()*scale,image.height()*scale
            self.add_item(index,{"kind":"Image"},((W-w)/2,(H-h)/2,(W+w)/2,(H+h)/2),png_bytes(image))
        elif content.text().strip():
            meta = {**self.text_style,"kind":"Text","text":content.text().strip()[:20000],"wrap":True}
            try:
                width,height = objects.measure(meta,W*.7)
            except ValueError as exc:
                self.error(exc)
                return
            self.add_item(index,meta,(W*.15,H*.2,W*.15+width,H*.2+height))
        else:
            self.notice("Copy some text or a picture first.")

    def rotate(self):
        page = self.doc.page
        self.change(lambda:page.set_rotation((page.rotation+90)%360),True)

    def delete_page(self):
        i = self.doc.index
        if len(self.doc.pdf)>1 and self.change(lambda:self.doc.pdf.delete_page(i),True):
            self.notice(f"Page {i+1} deleted. Press Ctrl+Z to undo.")

    def travel(self,redo=False):
        if not self.canvas.finish_text():
            return
        before = self.doc.index
        try:
            self.doc.travel(redo)
            self.sync(True,stay=self.doc.index==before)
        except Exception as exc:
            self.error(exc)

    def step(self,delta):
        self.go(self.doc.index+delta)

    def go(self,i):
        """Show a page from its top."""
        if self.doc and 0<=i<len(self.doc.pdf):
            changed = self.doc.index!=i
            self.doc.index = i
            if changed:
                self.remember_document()
            self.show_page()
            self.scroll_to(i)

    def follow(self,i):
        """Make a page active without scrolling."""
        if self.doc and self.doc.index!=i:
            self.doc.index = i
            self.show_page()

    def track(self):
        """Keep the active page in step with scrolling."""
        self.options.place()
        canvas = self.canvas
        if self.moving or not self.doc or not canvas.boxes or canvas.action and canvas.action["kind"]!="pan":
            return
        middle = self.area.verticalScrollBar().value()+self.area.viewport().height()*.45-max(0,canvas.y())
        from PySide6.QtCore import QPointF
        found = canvas.page_at(QPointF(0,middle))
        if not canvas.same_row(found,self.doc.index):
            self.follow(found)

    def scroll_to(self,i,fraction=0):
        if i<len(self.canvas.boxes):
            box = self.canvas.boxes[i]
            self.moving = True
            try:
                self.area.verticalScrollBar().setValue(round(box.top()+fraction*box.height()-14))
                if self.canvas.across>1 and self.canvas.width()<=self.area.viewport().width()+2:
                    pass
                elif self.canvas.across>1:
                    # Side by side: keep both pages of the row in view when they fit.
                    row = [b for n,b in enumerate(self.canvas.boxes) if self.canvas.same_row(n,i)]
                    middle = (row[0].left()+row[-1].right())/2
                    wanted = box.center().x() if row[-1].right()-row[0].left()>self.area.viewport().width() else middle
                    self.area.horizontalScrollBar().setValue(round(wanted-self.area.viewport().width()/2))
                elif self.fit or box.width()<=self.area.viewport().width():
                    # Pages can have different widths. Center the one being read.
                    self.area.horizontalScrollBar().setValue(round(box.center().x()-self.area.viewport().width()/2))
            finally:
                self.moving = False

    def position(self):
        """The active page and how far down it the view starts."""
        i = self.doc.index
        if i>=len(self.canvas.boxes):
            return i,0
        box = self.canvas.boxes[i]
        return i,(self.area.verticalScrollBar().value()+14-box.top())/max(1,box.height())

    def two_pages(self, cover=False):
        """Show pages side by side, two in a row, or one under the other again. Remembered for next time."""
        self.across = 1 if self.across==2 and self.cover==cover else 2
        self.cover = self.across==2 and cover
        self.settings.setValue("pagesCover","1" if self.cover else "0")
        self.settings.setValue("pagesAcross",str(self.across))
        if self.doc:
            index = self.doc.index
            self.refresh(keep=False)
            self.scroll_to(index)
        if self.cover:
            self.notice("Cover on the right, then pages 2 and 3 together. Click Book view again for one page at a time.")
            return
        self.notice("Two pages side by side. Click Two pages again for one at a time." if self.across==2
                    else "One page at a time.")

    def toggle_side(self):
        self.side.setVisible(not self.side.isVisible())

    def show_state(self):
        active = bool(self.doc)
        self.signature_bar.refresh()
        self.compact()
        self.filebar.setVisible(active)
        self.savebar.setVisible(active)
        self.home_button.setChecked(not active)
        if self.stack.currentWidget() is not self.file_page:
            self.stack.setCurrentWidget(self.editor if active else self.home_scroll)
        with QSignalBlocker(self.files):
            for i,session in enumerate(self.sessions):
                self.files.setTabText(i,("● " if session.doc.dirty else "")+session.path.name)
                self.files.setTabToolTip(i,str(session.path)+("\nUnsaved changes" if session.doc.dirty else ""))
                self.files.setTabIcon(i,icon("LockKeyhole","#45484c") if session.doc.password else QIcon())
            if active:
                self.files.setCurrentIndex(self.sessions.index(self.current))
        if self.files.property("idle")!=(not active):
            self.files.setProperty("idle",not active)
            self.files.style().unpolish(self.files)
            self.files.style().polish(self.files)
        if active:
            self.undo.setEnabled(bool(self.doc.past))
            self.redo.setEnabled(bool(self.doc.future))
            self.setWindowTitle(("* " if self.doc.dirty else "")+self.path.name+"  —  "+APP+" "+VERSION)
        else:
            self.setWindowTitle(f'{APP} {VERSION}')

    def show_file_page(self):
        if self.canvas.editor and not self.canvas.finish_text():
            return
        self.file_page.refresh()
        self.stack.setCurrentWidget(self.file_page)
        self.file_page.setFocus()

    def hide_file_page(self):
        self.stack.setCurrentWidget(self.editor if self.doc else self.home_scroll)
        self.show_state()

    def find_from_box(self):
        text = self.search_box.text().strip()
        if not text or not self.doc:
            return
        self.search_box.clear()
        self.show_find()
        self.find.query.setText(text)
        self.find.debounce.stop()
        self.find.begin()

    def show_page(self):
        """Update the page number, thumbnails and page buttons."""
        n,i = len(self.doc.pdf),self.doc.index
        with QSignalBlocker(self.pages):
            if self.pages.count()!=n:
                self.pages.clear()
                self.pages.addItems([str(j+1) for j in range(n)])
            self.pages.setCurrentRow(i)
            self.pages.viewport().update()
        with QSignalBlocker(self.number):
            self.number.setRange(1,n)
            self.number.setValue(i+1)
        self.total.setText(f"of {n}")
        self.count.setToolTip(f"{n} page{'s' if n!=1 else ''}")
        self.prev.setEnabled(i>0)
        self.next.setEnabled(i<n-1)
        self.pagebuttons[0].setEnabled(i>0)
        self.pagebuttons[1].setEnabled(i<n-1)
        self.pagebuttons[-1].setEnabled(n>1)

    def sync(self,structure=False,invalidate=True,stay=None):
        """Refresh the workspace after a change. Structural changes affect several pages."""
        self.show_state()
        i = self.doc.index
        if invalidate:
            self.find.invalidate()
            if structure:
                self.thumbs.cache.clear()
                self.canvas.invalidate()
            else:
                self.thumbs.cache.pop(i,None)
                self.canvas.invalidate(i)
        self.show_page()
        if self.side_stack.currentIndex()==1:
            self.show_bookmarks()
        self.show_files()
        self.read_bar.check()
        place = self.position()
        self.refresh(keep=False)
        self.scroll_to(i,place[1] if (not structure if stay is None else stay) else 0)
        self.canvas.selected_item()
        self.show_options()

    def fit_to(self,mode):
        self.fit = mode
        self.refresh()

    @staticmethod
    def slider_value(percent):
        """The zoom slider is even in steps of size: 50% to 100% is as far as 100% to 200%."""
        from math import log2
        return round(100*log2(max(1,percent)/100))

    def slide(self,value):
        if self.canvas.boxes:
            self.zoom(100*2**(value/100)/75/self.canvas.scale)

    def zoom_step(self,up):
        """Go to the next familiar zoom level."""
        now = self.canvas.scale*75
        levels = (10,25,33,50,67,75,90,100,110,125,150,175,200,250,300,400,500,600,800,1000,1200,1600)
        level = next((n for n in levels if n>now+.6),1600) if up else next((n for n in reversed(levels) if n<now-.6),10)
        self.zoom(level/75/self.canvas.scale)

    def zoom_menu(self):
        menu = QMenu(self)
        now = round(self.canvas.scale*75)
        def add(text,fn,on):
            action = menu.addAction(text,fn)
            action.setCheckable(True)
            action.setChecked(on)
        add("Fit width",lambda:self.fit_to("width"),self.fit=="width")
        add("Fit page",lambda:self.fit_to("page"),self.fit=="page")
        menu.addSeparator()
        for n in (50,75,100,125,150,200,300,400,800,1600):
            add(f"{n}%",lambda n=n:self.zoom(n/75/self.canvas.scale),not self.fit and now==n)
        place = self.percent.mapToGlobal(self.percent.rect().topLeft())
        menu.exec(place-menu.sizeHint().expandedTo(menu.minimumSize()).height()*QPoint(0,1))
        menu.deleteLater()

    def zoom(self,factor,reset=False,anchor=None):
        if not self.canvas.boxes:
            return
        across,down = self.area.horizontalScrollBar(),self.area.verticalScrollBar()
        view = self.area.viewport()
        from PySide6.QtCore import QPointF
        if anchor is None:
            anchor = QPointF(across.value()+view.width()/2,down.value()+view.height()/2)
        offset = anchor-QPointF(across.value(),down.value())
        page = self.canvas.page_at(anchor)
        spot = self.canvas.to_page(page,anchor,False)
        self.fit = None
        self.scale = 4/3 if reset else max(.08,min(16*4/3,self.scale*factor))
        self.refresh(keep=False)
        target = self.canvas.to_widget(page,spot.x(),spot.y())-offset
        across.setValue(round(target.x()))
        down.setValue(round(target.y()))

    def refresh(self,keep=True):
        if not self.doc:
            return
        place = self.position() if keep else None
        self.moving = True
        try:
            r = self.doc.page.rect
            across = self.across if len(self.doc.pdf)>1 else 1
            if self.fit:
                self.scale = (self.area.width()-72-GAP*(across-1))/(r.width*across)
                if self.fit=="page":
                    self.scale = min(self.scale,(self.area.height()-34)/r.height)
                else:
                    # Very wide windows would make text huge.
                    self.scale = min(self.scale,2)
            self.scale = max(.001,min(self.scale,60000/max(r.width,r.height)))
            self.canvas.refresh(self.scale,across,self.cover)
            self.percent.setText(f"{round(self.canvas.scale*75)}%")
            with QSignalBlocker(self.slider):
                self.slider.setValue(self.slider_value(self.canvas.scale*75))
        except Exception as exc:
            self.notice(f"Could not display this page. {exc}")
        finally:
            self.moving = False
        if place:
            self.scroll_to(*place)
        self.options.place()

    def eventFilter(self,obj,e):
        if e.type()==QEvent.Type.Resize and obj is self.area.viewport():
            self.options.place()
            if self.doc and self.fit:
                self.refit.start()
        return super().eventFilter(obj,e)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,"tools"):
            self.compact()


    # Open documents

    def add_session(self,session):
        self.sessions.append(session)
        with QSignalBlocker(self.files):
            i = self.files.addTab(session.path.name)
            close = button("","X",lambda:self.close_session(session),"Close  (Ctrl+W)",size=14)
            close.setFixedSize(22,22)
            self.files.setTabButton(i,QTabBar.ButtonPosition.LeftSide,None)
            self.files.setTabButton(i,QTabBar.ButtonPosition.RightSide,close)

    def pick_tab(self,i):
        if 0<=i<len(self.sessions) and self.sessions[i] is not self.current:
            self.activate(self.sessions[i])
            self.show_state()

    def activate(self,session):
        """Switch to an open document, or to the start screen with None."""
        if session is self.current:
            return True
        if self.current:
            if not self.canvas.finish_text():
                return False
            self.remember_document()
            old = self.current
            old.fit,old.scale,old.scroll = self.fit,self.scale,self.position()
        self.find.dismiss()
        self.canvas.clear()
        self.pages.clear()
        self.thumbs.cache.clear()
        self.current = session
        if session:
            self.fit,self.scale = session.fit,session.scale
            self.select("Hand")
            self.sync(True)
            if session.scroll:
                self.scroll_to(*session.scroll)
            # The first layout can change the available width.
            self.refit.start()
            self.canvas.setFocus()
        else:
            self.read_bar.stop()
            self.home.refresh()
            self.show_options()
            self.show_state()
        return True

    def show_home(self):
        self.activate(None)
        self.show_state()

    def confirm(self,session=None):
        """Ask about unsaved changes in one document."""
        session = session or self.current
        if session is self.current and not self.canvas.finish_text():
            return False
        if not session or not session.doc.dirty:
            return True
        opts = QMessageBox.StandardButton
        result = QMessageBox.question(self,APP,"Save changes to "+session.path.name+"?",
                                      opts.Save|opts.Discard|opts.Cancel,opts.Save)
        if result==opts.Save:
            self.activate(session)
            return self.save()
        return result==opts.Discard

    def closeEvent(self,e):
        for session in list(self.sessions):
            if not self.confirm(session):
                e.ignore()
                return
        self.read_bar.stop()
        self.remember_document()
        self.autosaver.stop()
        for session in self.sessions:
            self.writer.submit(self.recovery.discard,session.key)
        self.writer.shutdown(wait=True)
        if self.checker:
            self.checker.shutdown(wait=True,cancel_futures=True)
        self.recovery.finish()
        e.accept()

    def close_file(self):
        if self.current:
            self.close_session(self.current)

    def close_session(self,session,sure=False):
        if not sure and not self.confirm(session):
            return False
        i = self.sessions.index(session)
        if session is self.current:
            self.remember_document()
            rest = self.sessions[:i]+self.sessions[i+1:]
            self.activate(rest[min(i,len(rest)-1)] if rest else None)
        self.sessions.pop(i)
        with QSignalBlocker(self.files):
            self.files.removeTab(i)
        self.writer.submit(self.recovery.discard,session.key)
        session.doc.pdf.close()
        self.show_state()
        return True

    def start(self,doc,path,new=False,password=None):
        """Open a document in a new tab."""
        session = Session(Document(doc,new,password),path)
        if session.path.is_absolute():
            session.doc.index = min(self.recent.page(session.path),len(doc)-1)
        self.add_session(session)
        self.side.show()
        self.tab("Home")
        self.activate(session)
        self.remember_document()
        self.watch_signatures(session)
        self.show_state()
        count = len(self.attached())
        if count:
            self.notice(f"This PDF has {'an attached file' if count==1 else f'{count} attached files'}. See Files in the left panel.")

    # Crash recovery

    def autosave(self):
        """Write unsaved work to the Data folder, away from the original file."""
        if self.canvas.action or self.canvas.editor:
            return
        for session in self.sessions:
            doc = session.doc
            if doc.rev==session.autosaved:
                continue
            if not doc.dirty:
                self.writer.submit(self.recovery.discard,session.key)
            else:
                # Recovery copies of protected files are protected with the same password.
                content = doc.pdf.tobytes(garbage=0,deflate=False,**protection.options(doc.password)) if doc.password else raw_bytes(doc.pdf)
                details = {"name":session.path.name,"path":str(session.path) if session.path.is_absolute() else "",
                           "time":datetime.now().isoformat(timespec="seconds"),"page":doc.index,"stamp":session.stamp}
                self.writer.submit(self.recovery.write,session.key,content,details)
            session.autosaved = doc.rev

    def offer_recovery(self):
        found = self.recovery.abandoned()
        if not found:
            return
        from studio import Sheet
        dialog = Sheet(self,"Recover unsaved work","The editor closed before these changes were saved.",520)
        for item in found[:8]:
            when = str(item.get("time","")).replace("T","  ")
            dialog.col.addWidget(label(item["name"]+"     "+when,14,INK,500))
        choice = []
        row = hbox(gap=8)
        def pick(name):
            choice.append(name)
            dialog.accept()
        row.addWidget(button("Delete them","Trash2",lambda:pick("delete")))
        row.addStretch()
        row.addWidget(button("Decide later",None,dialog.reject))
        row.addWidget(button("Recover","Check",lambda:pick("recover"),style="primary"))
        dialog.col.addLayout(row)
        dialog.exec()
        dialog.deleteLater()
        if choice==["recover"]:
            for item in found:
                self.recover(item)
        elif choice==["delete"]:
            for item in found:
                self.recovery.forget(item)

    def recover(self,item):
        try:
            doc,password = self.read_pdf(item["file"])
            if doc is None:
                return False
            self.start(doc,item.get("path") or item["name"],True,password)
            session = self.current
            session.doc.index = min(max(0,int(item.get("page",0))),len(doc)-1)
            stamp = item.get("stamp")
            session.stamp = tuple(stamp) if stamp else session.stamp
            session.autosaved = None
            self.go(session.doc.index)
            # Keep the old copy until this window has written its own.
            self.autosave()
            self.writer.submit(self.recovery.forget,item)
            return True
        except Exception as exc:
            self.error(exc)
            return False

    def open_backups(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.data.root/"Backups")))

    def toggle_theme(self):
        """Rebuild the window in the other colors, keeping every open document."""
        if not self.canvas.finish_text():
            return
        mode = "light" if theme.mode=="dark" else "dark"
        self.settings.setValue("theme",mode)
        self.settings.sync()
        current,place = self.current,self.position() if self.current else None
        self.activate(None)
        self.autosaver.stop()
        self.writer.shutdown(wait=True)
        use_theme(mode)
        window = Window(self.settings,self.data,self.sessions,self.recovery)
        window.setGeometry(self.geometry())
        window.setWindowState(self.windowState())
        if current:
            window.activate(current)
            window.scroll_to(*place)
        QApplication.instance().setProperty("window",None)
        QApplication.instance().main_window = window
        window.show_state()
        if self.isVisible():
            window.show()
        self.sessions = []
        self.hide()
        self.deleteLater()

    def choose(self,action=None):
        path = QFileDialog.getOpenFileName(self,"Open a file","",FILTER+";;"+PDFS)[0]
        if path and self.open_path(path):
            if action=="ocr":
                self.tab("Convert")
                self.recognize_text()
            elif action=="compress":
                self.tab("Convert")
                self.compress_pdf()
            elif action=="organize":
                self.tab("Pages")
                self.organize()
            elif action=="protect":
                self.unlock() if self.doc.password else self.protect()
            elif action=="sign":
                self.notice("Click a form field to type in it, or choose Sign or Add text above.")
            elif action in ("split","convert"):
                self.export(action=="split")

    def read_pdf(self,path):
        password = None
        while True:
            try:
                doc = open_pdf(path,password)
                return doc, protection.describe(doc,password)
            except PasswordRequired as exc:
                password, ok = QInputDialog.getText(self,"Protected PDF",
                    f"{Path(path).name}\n{exc}", QLineEdit.EchoMode.Password)
                if not ok:
                    return None,None

    def read_file(self,path):
        """Open a PDF, or convert another kind of file. Returns (document, password)."""
        path = Path(path)
        kind = path.suffix.casefold()
        if kind==".pdf" or kind not in READABLE:
            return self.read_pdf(path)
        progress = QProgressDialog("Converting "+path.name+"…","Cancel",0,0,self)
        progress.setWindowTitle(APP)
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setMinimumDuration(0)
        if kind in OFFICE or kind in WEB:
            progress.show()
        def tick():
            QApplication.processEvents()
            return not progress.wasCanceled()
        try:
            return to_pdf(path,self.data.root/"Temp",tick),None
        except Cancelled:
            self.notice("Conversion cancelled.")
            return None,None
        finally:
            progress.close()
            progress.deleteLater()

    def open_path(self,path):
        path = Path(path)
        for session in self.sessions:
            if session.path.is_absolute() and same_file(session.path,path):
                return self.activate(session)
        if not self.canvas.finish_text():
            return False
        try:
            doc,password = self.read_file(path)
            if doc is not None and path.suffix.casefold() in READABLE-{".pdf"}:
                self.start(doc,self.free_name(path.stem),True)
                self.notice("Converted "+path.name+" to PDF. The original file is unchanged. Save to keep the PDF.")
                return True
            if doc is not None:
                self.start(doc,path.resolve(),password=password)
                return True
        except FileNotFoundError:
            self.error("This file has been moved or deleted.\n\n"+str(path))
        except Exception as exc:
            self.error(exc)
        return False

    def blank(self):
        doc = pdf.open()
        doc.new_page(width=595,height=842)
        self.start(doc,self.free_name("Untitled"),True)

    def free_name(self,stem):
        """A name that differs from the other open, unsaved documents."""
        used = {session.path.name for session in self.sessions}
        name,number = stem+".pdf",2
        while name in used:
            name,number = f"{stem} {number}.pdf",number+1
        return name

    def merge(self):
        paths = QFileDialog.getOpenFileNames(self,"Select files to combine","",FILTER)[0]
        if paths:
            self.combine(paths,review=True)

    def convert(self):
        paths = QFileDialog.getOpenFileNames(self,"Select files to turn into PDF pages","",FILTER)[0]
        if len(paths)==1 and not self.doc:
            self.open_path(paths[0])
        elif paths:
            self.combine(paths)

    def combine(self,paths,images=False,replace=False,review=False):
        result = pdf.open()
        private = False
        labels = []
        try:
            if review and self.doc and not replace:
                result.insert_pdf(self.doc.pdf)
                labels.extend((self.path.name,i+1) for i in range(len(result)))
            for path in paths:
                offset = len(result)
                if images or Path(path).suffix.casefold() in IMAGE_EXTENSIONS:
                    for frame in image_pages(path):
                        add_image_page(result,frame)
                else:
                    source, password = self.read_file(path)
                    if source is None:
                        result.close()
                        return
                    private |= bool(password)
                    with source:
                        result.insert_pdf(source)
                if review:
                    labels.extend((Path(path).name,i+1) for i in range(len(result)-offset))
        except Exception as exc:
            result.close()
            self.error(exc)
            return
        combined_password = self.doc.password if self.doc and not replace else None
        if private:
            opts = QMessageBox.StandardButton
            msg = ("The combined PDF will use the current document’s password."
                   if combined_password else "Choose a new password for the combined PDF.")
            if QMessageBox.question(self,APP,"One or more files are protected. "+msg+" Continue?",
                                    opts.Yes|opts.No,opts.No)!=opts.Yes:
                result.close()
                return
            if not combined_password:
                combined_password = self.new_password()
                if not combined_password:
                    result.close()
                    return
        if review:
            from merge_review import MergeReview
            dialog = MergeReview(self,result,labels)
            try:
                if not dialog.exec() or not dialog.selected():
                    result.close()
                    return
                selected = dialog.selected()
                if len(selected)!=len(result):
                    result.select(selected)
                self.start(result,self.free_name("Merged"),True,combined_password)
            except Exception as exc:
                if not self.doc or self.doc.pdf is not result:
                    result.close()
                self.error(exc)
            finally:
                dialog.timer.stop()
                dialog.deleteLater()
            return
        if self.doc and not replace:
            def insert():
                self.doc.index += 1
                self.doc.pdf.insert_pdf(result,start_at=self.doc.index)
            if self.change(insert,True):
                self.doc.password = combined_password
                self.show_state()
            result.close()
        else:
            all_images = images or all(Path(path).suffix.casefold() in IMAGE_EXTENSIONS for path in paths)
            self.start(result,self.free_name("Images" if all_images else "Merged"),True,combined_password)

    def destination(self,name):
        path = QFileDialog.getSaveFileName(self,"Save PDF as",str(name),PDFS)[0]
        if path and not path.lower().endswith(".pdf"):
            path += ".pdf"
            if Path(path).exists():
                buttons = QMessageBox.StandardButton
                if QMessageBox.question(self,APP,"Replace "+Path(path).name+"?",
                                        buttons.Yes|buttons.No,buttons.No)!=buttons.Yes:
                    return ""
        return path

    def new_password(self):
        dialog = ProtectDialog(self)
        try:
            return dialog.value() if dialog.exec() else None
        finally:
            dialog.forget()
            dialog.deleteLater()

    def ask_opening(self,password,source):
        """Editing needed the full-access password. The separate opening one must be kept too."""
        text = "This PDF also has a separate password for opening it. Enter that password so the saved file keeps it."
        while True:
            opening,ok = QInputDialog.getText(self,"Keep the opening password",text,QLineEdit.EchoMode.Password)
            if not ok:
                self.notice("Not saved. The opening password is needed to keep the file’s protection.")
                return None
            try:
                known = not (source.is_absolute() and source.exists()) or protection.opens(source,opening)
            except Exception:
                known = True
            if opening and known:
                return protection.Password(password,opening,password.allowed)
            text = "That isn’t the password for opening this PDF. Please try again."

    def many_files(self):
        from batch_dialog import BatchDialog
        dialog = BatchDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def protect(self):
        password = self.new_password()
        if password:
            self.save(password)

    def unlock(self):
        """Save a copy without the password. The file was already opened with it."""
        if not self.doc.password:
            self.notice("This PDF has no password.")
            return False
        if not self.canvas.finish_text():
            return False
        path = self.destination(self.path.with_name(self.path.stem+" - unlocked.pdf"))
        if not path:
            return False
        if any(s.path.is_absolute() and same_file(s.path,path) for s in self.sessions):
            self.error("That file is open in a tab. Choose a different name for the unlocked copy.")
            return False
        try:
            if Path(path).exists():
                self.data.backup(path)
            write_copy(self.doc.pdf,path)
        except Exception as exc:
            self.error(exc)
            return False
        self.notice("Saved "+Path(path).name+" without a password. The protected file is unchanged.")
        return True

    def save_as(self):
        return self.save(as_new=True)

    def save(self,password=None,as_new=False):
        """Save to the same file, or ask for a name when there isn't one yet."""
        if not self.canvas.finish_text():
            return False
        session,target = self.current,self.path
        fresh = as_new or bool(password) or not target.is_absolute()
        buttons = QMessageBox.StandardButton
        if fresh:
            if password:
                target = target.with_name(target.stem+" - protected.pdf")
            path = self.destination(target)
            if not path:
                return False
            path = Path(path)
            if any(s is not session and s.path.is_absolute() and same_file(s.path,path) for s in self.sessions):
                self.error("That file is open in another tab. Choose a different name.")
                return False
        else:
            path = target
        # Save As can resolve to the current file, including via a path alias.
        # Keep the overwrite warnings even when a file picker was used.
        if not fresh or (self.path.is_absolute() and same_file(self.path,path)):
            if not fresh and not self.doc.dirty and path.exists():
                self.notice("Everything is already saved.")
                return True
            if self.doc.pdf.get_sigflags()>0 and (fresh or not session.backed_up):
                if QMessageBox.question(self,APP,"This PDF contains digital signature fields. Saving changes can invalidate signatures. "
                        "Use Save as to keep the signed original.\n\nSave over this file anyway?",
                        buttons.Yes|buttons.No,buttons.No)!=buttons.Yes:
                    return False
            if session.signature_stale or (session.stamp and session.file_stamp() and session.stamp!=session.file_stamp()):
                if QMessageBox.question(self,APP,path.name+" was changed by another program after you opened it. Replace it with your version? "
                        "A backup of the other version will be kept.",buttons.Yes|buttons.No,buttons.No)!=buttons.Yes:
                    return False
                session.backed_up = False
        password = password or self.doc.password
        if isinstance(password,protection.Password) and password.opening is None:
            password = self.ask_opening(password,target)
            if password is None:
                return False
        try:
            if path.exists() and (fresh or not session.backed_up):
                self.data.backup(path)
            session.signed_digest = write_copy(self.doc.pdf,path,password)
        except PermissionError:
            self.error(f"{path.name} is read-only or open in another program. Close it there, or use Save as to choose another name.")
            return False
        except Exception as exc:
            self.error(exc)
            return False
        self.path = path.resolve()
        session.signature_stale = False
        session.stamp = session.file_stamp()
        session.backed_up = True
        self.doc.password = password
        self.doc.saved = session.autosaved = self.doc.rev
        self.writer.submit(self.recovery.discard,session.key)
        self.remember_document()
        self.watch_signatures()
        self.show_state()
        self.notice("Saved "+self.path.name)
        return True

    def export(self,split=False,kind=None):
        dialog = ExportDialog(self,split,kind)
        try:
            if not dialog.exec():
                return
            folder = QFileDialog.getExistingDirectory(self,"Choose a destination folder",
                        str(self.path.parent) if self.path.is_absolute() else "")
            if not folder:
                return
            progress = QProgressDialog("Exporting pages…","Cancel",0,len(dialog.pages),self)
            progress.setWindowTitle(dialog.windowTitle())
            progress.setWindowModality(Qt.WindowModality.ApplicationModal)
            progress.setMinimumDuration(300)
            progress.setAutoReset(False)
            if dialog.kind=="pptx":
                progress.show()
            def update(i,total):
                progress.setLabelText(f"Exporting pages…   {i} of {total}")
                progress.setValue(i)
                QApplication.processEvents()
                return not progress.wasCanceled()
            try:
                result = self.doc.export(folder,self.path.stem,dialog.pages,dialog.kind,
                                         dialog.group.value(),dialog.dpi.currentData(),update,dialog.table_strategy.currentData(),dialog.split)
            finally:
                progress.close()
                progress.deleteLater()
            if result:
                self.notice("Exported to "+str(result))
                self.show_export_result(result)
            else:
                self.notice("Export cancelled.")
        except Exception as exc:
            self.error(exc)
        finally:
            dialog.deleteLater()

    def extract(self):
        spec,ok = QInputDialog.getText(self,"Extract pages","Pages to save, for example 1, 3-5",
                                       text=str(self.doc.index+1))
        if not ok:
            return
        try:
            pages = page_range(spec,len(self.doc.pdf))
            path = self.destination(self.path.with_name(self.path.stem+" - pages.pdf"))
            if path:
                self.doc.extract(pages,path)
                self.notice(f"Extracted {len(pages)} page(s) into "+Path(path).name)
        except Exception as exc:
            self.error(exc)

    def dragEnterEvent(self,e):
        urls = e.mimeData().urls()
        if urls and all(u.isLocalFile() and Path(u.toLocalFile()).suffix.casefold() in READABLE for u in urls):
            e.acceptProposedAction()
            self.home.hero.active = True
            self.home.hero.update()

    def over_side(self,e):
        """Files dragged over the sidebar can be combined with the open PDF."""
        return bool(self.current and self.side.isVisible() and e.mimeData().urls()
                    and self.side.rect().contains(self.side.mapFrom(self,e.position().toPoint())))

    def dragMoveEvent(self,e):
        self.show_replace_hint(self.over_side(e),len(e.mimeData().urls())>1)
        e.acceptProposedAction()

    def show_replace_hint(self,shown,multiple=False):
        self.merge_hint.setVisible(shown)
        if shown:
            rect = self.side.rect().adjusted(6,6,-6,-6)
            if not multiple:
                rect.setBottom(self.side.height()*45//100-4)
            self.merge_hint.setGeometry(rect)
            self.merge_hint.raise_()
        shown = shown and not multiple
        if shown:
            name = self.path.name
            self.replace_hint.setText("Drop to replace\n"+(name if len(name)<24 else name[:21]+"…"))
            self.replace_hint.setGeometry(self.side.rect().adjusted(6,self.side.height()*45//100+4,-6,-6))
            self.replace_hint.raise_()
        self.replace_hint.setVisible(shown)

    def replace_document(self,path):
        """Open a file in place of the current one. The earlier file on the disk is not touched."""
        old = self.current
        if old.path.is_absolute() and same_file(old.path,path):
            self.notice("This PDF is already open.")
            return False
        if not self.confirm(old):
            return False
        self.activate(old)
        place = self.sessions.index(old)
        if not self.open_path(path) or self.current is old:
            return False
        self.close_session(old,True)
        now = self.sessions.index(self.current)
        if now!=place:
            with QSignalBlocker(self.files):
                self.files.moveTab(now,place)
            self.sessions.insert(place,self.sessions.pop(now))
            self.show_state()
        self.notice(f"Now showing {self.path.name}. {old.path.name} was closed"+(" and its file is unchanged." if old.path.is_absolute() else "."))
        return True

    def dragLeaveEvent(self,e):
        self.show_replace_hint(False)
        self.home.hero.active = False
        self.home.hero.update()

    def dropEvent(self,e):
        replace = self.over_side(e)
        self.dragLeaveEvent(e)
        paths = [u.toLocalFile() for u in e.mimeData().urls()]
        e.acceptProposedAction()
        if replace and (len(paths)>1 or self.side.mapFrom(self,e.position().toPoint()).y()<self.side.height()*45//100):
            self.combine(paths,review=True)
        elif replace:
            self.replace_document(paths[0])
        elif len(paths)==1:
            self.open_path(paths[0])
        elif paths:
            if not any(Path(p).suffix.casefold() in IMAGE_EXTENSIONS for p in paths):
                box = QMessageBox(self)
                box.setWindowTitle(APP)
                box.setText(f"You dropped {len(paths)} files.")
                box.setInformativeText("Open each in its own tab, or combine them into one new PDF?")
                separate = box.addButton("Open separately",QMessageBox.ButtonRole.AcceptRole)
                together = box.addButton("Combine",QMessageBox.ButtonRole.AcceptRole)
                box.addButton(QMessageBox.StandardButton.Cancel)
                box.exec()
                if box.clickedButton() is separate:
                    for path in paths:
                        self.open_path(path)
                    return
                if box.clickedButton() is not together:
                    return
            self.combine(paths,replace=True,review=all(Path(p).suffix.casefold()==".pdf" for p in paths))

    def check_updates(self,automatic=False):
        import threading
        import queue
        import updates
        if getattr(self,"checking",False) or getattr(self,"pending_release",None):
            return
        self.checking = True
        control = self.home.updates
        control.setEnabled(False)
        control.setText("Checking for updates…")
        folder = self.data.root
        result = queue.Queue()

        def worker():
            try:
                result.put((updates.check(VERSION,folder),None))
            except Exception as exc:
                result.put((None,exc))

        def finish():
            if result.empty():
                return
            poll.stop()
            poll.deleteLater()
            self.checking = False
            version,error = result.get()
            self.pending_release = version
            control.setEnabled(not version)
            control.setText(f"{version} ready · Reopen app" if version else "Check for updates")
            if error is not None:
                control.setToolTip(f"Update unavailable ({type(error).__name__}). Check your connection and retry.")
                if not automatic:
                    self.error(control.toolTip())
            elif version:
                self.notice(f"Version {version} installed. Open it from the Start menu when ready.")
            elif not automatic:
                QMessageBox.information(self,APP,f"Version {VERSION} is up to date.")

        poll = QTimer(self)
        poll.timeout.connect(finish)
        poll.start(250)
        threading.Thread(target=worker,daemon=True).start()

    def mobile_app(self):
        from PySide6.QtWidgets import QComboBox
        import codes
        dialog = QDialog(self)
        dialog.setWindowTitle("Mobile app · MH PDF Editor")
        layout = vbox(dialog,(24,18,24,18),10)
        layout.addWidget(label("Get MH PDF Editor on your phone",19,INK,600))
        platform = QComboBox()
        platform.setAccessibleName("Phone type")
        platform.addItem("Android  ·  Download APK",ANDROID_APK)
        platform.addItem("iPhone  ·  Install web app",MOBILE_URL)
        layout.addWidget(platform)
        qr = QLabel()
        qr.setObjectName("mobileQr")
        qr.setAlignment(CENTER)
        qr.setStyleSheet("background:white;padding:12px;border-radius:10px")
        layout.addWidget(qr)
        instructions = label("",13,INK)
        layout.addWidget(instructions)

        def show_code(index):
            dialog.qr_bytes = codes.picture(platform.currentData())
            pix = QPixmap()
            pix.loadFromData(dialog.qr_bytes)
            qr.setPixmap(pix.scaledToWidth(280,Qt.TransformationMode.FastTransformation))
            qr.setAccessibleName("Android APK QR code" if index==0 else "iPhone web app QR code")
            instructions.setText("Scan with your Android camera to download the APK.\nOpen the downloaded file and choose Install." if index==0 else
                                 "Scan with your iPhone camera and open in Safari.\nChoose Share → Add to Home Screen.")

        platform.currentIndexChanged.connect(show_code)
        show_code(0)
        row = hbox(gap=8)
        row.addWidget(button("Copy link","Copy",lambda:QApplication.clipboard().setText(platform.currentData())))
        row.addStretch()
        row.addWidget(button("Done","Check",dialog.accept,style="primary"))
        layout.addLayout(row)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def help(self):
        from PySide6.QtWidgets import QTextBrowser
        dialog=QDialog(self)
        dialog.setWindowTitle(f"{APP} {VERSION} - Help")
        dialog.setMinimumSize(380,280)
        dialog.resize(660,min(560,self.screen().availableGeometry().height()-60))
        layout=vbox(dialog,(22,18,22,18),12)
        browser=QTextBrowser()
        browser.setAccessibleName("Editor help")
        browser.setOpenExternalLinks(False)
        browser.setStyleSheet("border:0;background:transparent")
        browser.setHtml(f"""<h3>MH PDF Editor &nbsp; {VERSION}</h3>
        <p>Open a PDF with <b>Ctrl+O</b> or drop it on the window. Each file opens in its own tab. Drop it on the green Merge area of the page list to choose pages in a new tab, or use the red area to replace the open PDF.
        Press <b>Ctrl+K</b> to find any tool by name.</p>
        <h4>Change text</h4>
        <p>Double-click words, or choose <b>Edit text</b> and click them, then type on the page. The original font, size and color are kept when the font
        has the letters you type. The app tells you when it had to use another font. Surrounding text does not reflow.</p>
        <h4>Add things</h4>
        <p>A whole paragraph is edited at once and its lines flow again. Turn off <b>Whole paragraphs</b> to change one line.
        <b>Ctrl+H</b> opens Find and replace. Choose <b>Replace all</b> to review and select individual matches. Click a picture with <b>Edit text</b> to replace, move, save or delete it.</p>
        <p>Double-click a photo in Hand mode or use <b>Convert &gt; Read scans</b> to recognize words, even on a page with existing text. Click a recognized line with <b>Edit text</b>. When scanned lines overlap, click inside the smaller word box, even on a rotated page. Choose <b>Cancel edit</b> to abandon just the current edit. On tinted scans, longer words and lines can match the surrounding paper and stroke weight. Leave room on the right for longer lines. Click the first recognized line, then <b>Edit more lines</b>. Choose the line count before typing. Centered paragraphs wrap to the original width of each row. Keep one line per row or choose <b>Wrap paragraph</b> to fit the existing rows. Check spacing after saving. Check the result at high zoom before saving. This works for English and Hindi. For a picture on a page, click it and choose Read the words in it.</p>
        <p>In Edit text or an added text box, select letters before pressing <b>Ctrl+B</b> (bold), <b>Ctrl+I</b> (italic), <b>Ctrl+U</b> (underline) or Delete. Selection formatting is unavailable in scanned text and original paragraphs that require complex shaping. Choose <b>Mobile app</b> on Home for the installation QR code.</p>
        <p><b>Add text</b>, <b>Image</b>, <b>Sign</b>, <b>Stamp</b> and shapes stay movable, even after saving. Click one to move, resize,
        recolor or delete it. Arrow keys nudge it. <b>Edit > Fix marks</b> makes them a permanent part of the page.</p>
        <p><b>Tick</b> puts a tick, cross or dot in the boxes of a printed form. Click a box to tick it, and click the tick to remove it.</p>
        <p><b>Link</b> makes words or a picture open a website, an e-mail or another page. Drag over the place, or select words and choose <b>Link</b>. Right-click a link to change or remove it.</p>
        <h4>Fill forms</h4>
        <p><b>Forms > Find fields</b> makes a printed form fillable: it finds blank lines, boxes and empty table cells, also on scans. To remove a field it made by mistake, choose <b>Edit field</b>, click the field, then <b>Delete field</b>.</p>
        <p>Click a field and type. Tab moves to the next text field. <b>Forms > Flatten copy</b> saves a completed copy with fixed answers.</p>
        <h4>Read, copy and comment</h4>
        <p>Drag across words to select them, then copy or highlight. <b>Ctrl+F</b> searches the document.
        Choose <b>Advanced</b> or press <b>Ctrl+Shift+F</b> for a list of matching text blocks, comments, bookmarks and form values. Use <b>Choose PDFs</b> to select several files, even from the start screen with Ctrl+Shift+F. Open tabs use your current edits. Double-click a result to open its page. Select Details for skipped files. Password fields are excluded. For image-only pages, run Recognize text first. OCR ignores narrow solid stripes along the top and bottom of a page. Check word spacing and names before saving.
        <b>Note</b> adds a comment.</p>
        <h4>Saving</h4>
        <p><b>Ctrl+S</b> saves to the same file. The earlier version goes to the backups folder, in the menu (three dots).
        <b>Ctrl+Shift+S</b> saves under a new name. Choose a different file to keep the original. Selecting the open file still checks for outside changes and signature risks. Unsaved work is stored every 15 seconds in case of a crash.</p>
        <h4>Scans and photos</h4>
        <p>In <b>Convert &gt; Read scans</b>, tick <b>Review uncertain words</b> to compare two readings. Select a row to see the original scan. The first reading is kept. Both readings can miss errors.</p>
        <p><b>Scan photos</b> turns phone photos of paper into straight, clean pages. Check that the green line follows the paper, and drag its dots if not. iPhone photos (HEIC) work too.
        For an ID card, choose <b>ID card, front and back</b> as the page. <b>Convert > Read scans</b> makes English and Hindi scans searchable. <b>Pages > Straighten</b> turns crooked scans upright. <b>Files to PDF</b> imports every page of a multi-page TIFF.</p>
        <h4>Signing and stamps</h4>
        <p><b>Sign</b> can add the date and your name below. A photo works too: only the signature or stamp is taken from it. <b>Initials</b> makes a small mark. <b>Stamp</b> makes round, oval and rectangular stamps with your logo.
        Select a placed item and choose <b>More pages</b> to repeat it. Right-click a repeated item to delete it from all pages.</p>
        <h4>Headers and footers</h4>
        <p><b>Pages > Header and footer</b> puts text, page numbers, the date or the file name on the pages. Choose it again to change or remove them.</p>
        <h4>Page size and splitting</h4>
        <p><b>Pages > Page size</b> puts pages on A4 or other paper. Everything you added moves along.</p>
        <p><b>Pages > Split</b> makes parts by number of pages, bookmarks or file size. No bookmarks yet? Choose <b>Pages > Bookmarks > Find headings</b>.</p>
        <h4>QR codes</h4>
        <p><b>Edit > QR code</b> makes codes for websites, UPI payments, Wi-Fi and more, and can read the codes on a page. Scan a payment code once with your own phone before you share it.</p>
        <h4>One form for many people</h4>
        <p><b>Forms > Fill from a list</b> fills the form for every row of an Excel or CSV list. <b>Save an empty list</b> makes a list that fits the form.</p>
        <h4>Watermark</h4>
        <p><b>Pages > Watermark</b> puts words or a logo across the pages. Choose it again to change or remove it.</p>
        <h4>Private details</h4>
        <p><b>Protect > Private details</b> finds phone numbers, e-mail addresses, Aadhaar, PAN, card and bank numbers, and any words you type. The ones you leave ticked are deleted from the PDF for good. Attached files are listed separately and their contents are not searched. Tick <b>Remove all attached files</b> to remove them too. Ctrl+Z restores the entire change. Look through the pages before you share it.</p>
        <h4>Passwords and limits</h4>
        <p><b>Protect PDF</b> can also limit printing, copying and changes. <b>Many files</b> locks, unlocks or converts several files together.</p>
        <h4>Converting</h4>
        <p>Open or drop a Word, Excel, PowerPoint, web, text, CSV, Markdown or picture file to turn it into a PDF. Office files need Microsoft Office on this computer.
        <b>Convert</b> saves the PDF as Word, Excel, PowerPoint, pictures, a web page or text.</p>
        <h4>Smaller files</h4>
        <p><b>Convert > Compress</b> saves a smaller copy. Choose <b>Under a size limit</b> when a website accepts only files up to, for example, 200 KB.</p>
        <h4>Archive copies</h4>
        <p><b>Convert > Archive copy</b> saves a PDF/A-2b copy for long-term storage. Form answers, comments and stamps become a fixed part of its pages.</p>
        <p><b>Pages &gt; Compare</b> checks words, colors, layout and links. Compare uses thumbnails to match scans and pages with identical text but different graphics. Purple boxes show changed links. Blue boxes show changed sticky notes. Review the report before sharing it because it includes old and new addresses and note text.</p>
        <h4>Privacy</h4>
        <p>Files are processed on this computer. <b>White out</b> only covers content. Use <b>Protect > Redact</b> to remove it.
        <b>Sign</b> and <b>Stamp</b> add pictures. <b>Protect > Certificate</b> adds a real digital signature, and <b>Verify signatures</b> shows who signed and whether the file changed. A signed PDF says this by itself when you open it: <b>Signature valid</b> means the signed content passed the offline check and the signer is confirmed. Expired and not-yet-valid certificates have separate warnings. Choose <b>Details &gt; Check multiple PDFs</b> to review saved files together. Choose <b>Details &gt; Save report</b> for a text record of the checked file and each signer. <b>Check incomplete</b> means that validation could not finish. Use Details to retry. If <b>File changed on disk</b> appears, save any edits under another name, then close and reopen the changed PDF before verifying it. To confirm someone you know, choose <b>Details > Trust this signer</b>. The check works without internet, so it can’t see whether a certificate was cancelled. Editing a signed PDF breaks its signatures.
        Password protection does not apply to exported pictures, Word, Excel or text files.</p>
        <p><b>Ctrl+Z</b> undo &nbsp; <b>Ctrl+Y</b> redo &nbsp; <b>Del</b> delete item &nbsp; <b>Ctrl+D</b> duplicate &nbsp; <b>Esc</b> finish or cancel<br>
        <b>Ctrl+0</b> fit page &nbsp; <b>Ctrl+1</b> 100% &nbsp; <b>Ctrl+wheel</b> zoom &nbsp; <b>Ctrl+W</b> close tab &nbsp; <b>F11</b> full screen &nbsp; <b>Ctrl+F1</b> fold the ribbon</p>
        <p><b>Compress PDF</b> saves a separate copy. Cancel during the quality check to retry with a different size limit.</p>
        <p><b>Files attached to a PDF</b> are under <b>Files</b> in the left panel: open, save, add or remove them. <b>Edit &gt; Snapshot</b> copies part of a page as a picture. Hold <b>Shift</b> while dragging to save a PNG instead. <b>Home &gt; Read aloud</b> starts at the first selected word and continues through later pages. With no selection, it starts at the top of the current page. For Hindi, add a Hindi voice in Windows Settings &gt; Time &amp; language &gt; Speech &gt; Manage voices. Read aloud switches voices automatically for Hindi and English. The Pages list follows along and keeps the current page in view. <b>Home &gt; Two pages</b> shows pages side by side. <b>Home &gt; Book view</b> puts the cover alone on the right, then pairs pages 2 and 3, 4 and 5, and so on. Click again for one page at a time.</p>""")
        layout.addWidget(browser,1)
        row=hbox()
        row.addStretch()
        row.addWidget(button("Close",None,dialog.accept,style="primary"))
        layout.addLayout(row)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()


def same_file(a,b):
    return str(Path(a).resolve()).casefold()==str(Path(b).resolve()).casefold()


def test_folder():
    """One private Data folder per test process, removed at the end."""
    app = QApplication.instance()
    if not getattr(app,"test_data",None):
        from tempfile import TemporaryDirectory
        app.test_data = TemporaryDirectory(prefix="MH-PDF-data-",ignore_cleanup_errors=True)
    return app.test_data.name


def use_theme(mode):
    app = QApplication.instance()
    theme.mode = mode if mode in ("light","dark") else "light"
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if theme.mode=="dark" else Qt.ColorScheme.Light)
    app.setPalette(app.style().standardPalette())
    app.setStyleSheet(theme.sheet(STYLE))


def report_errors(data):
    """Log unexpected errors and keep the editor open."""
    import traceback
    log = data.root/"errors.log"
    def handle(kind,exc,trace):
        try:
            if log.exists() and log.stat().st_size>500_000:
                log.unlink()
            with log.open("a",encoding="utf-8") as output:
                output.write(f"{datetime.now().isoformat(timespec='seconds')}  {VERSION}\n")
                output.write("".join(traceback.format_exception(kind,exc,trace))+"\n")
        except OSError:
            pass
        window = getattr(QApplication.instance(),"main_window",None)
        if window:
            window.notice("Something went wrong with that action. Your document is still open. Details are in Data\\errors.log.")
    sys.excepthook = handle


def application(data=None):
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setApplicationVersion(VERSION)
    app.setProperty("testMode","--self-test" in sys.argv or Path(sys.argv[0]).stem.startswith("test_"))
    app.setStyle("Fusion")
    use_theme(str(data.settings.value("theme","light")) if data else "light")
    app.setWindowIcon(QIcon(str(ASSETS/"app.ico")))
    return app


if __name__=="__main__":
    if "--self-test" in sys.argv:
        app = application()
        from selfcheck import check
        check(app,Window())
        sys.exit(0)
    data = AppData()
    data.use_temp()
    report_errors(data)
    app = application(data)
    app.main_window = window = Window(data=data)
    screen = app.primaryScreen().availableGeometry()
    if screen.height()<870 or screen.width()<1240:
        window.showMaximized()
    else:
        window.show()
    for argument in sys.argv[1:]:
        if Path(argument).suffix.casefold() in READABLE:
            window.open_path(argument)
    QTimer.singleShot(0,window.offer_recovery)
    if getattr(sys,"frozen",False) and not os.environ.get("MH_PDF_DATA"):
        window.update_timer = QTimer(window)
        window.update_timer.timeout.connect(lambda: window.check_updates(True))
        window.update_timer.start(6*60*60*1000)
        QTimer.singleShot(15000,lambda: window.check_updates(True))
    sys.exit(app.exec())
