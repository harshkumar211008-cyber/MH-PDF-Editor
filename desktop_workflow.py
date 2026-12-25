"""Tool discovery and recent document navigation."""
from dataclasses import dataclass
from pathlib import Path
import json
import theme
from PySide6.QtCore import Qt, QSettings, QEvent
from PySide6.QtWidgets import (QApplication, QDialog, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QLabel)
from widgets import button, label, vbox, hbox, icon, INK, MUTED


@dataclass
class Command:
    name: str
    group: str
    keywords: str
    action: object
    document: bool = True


class RecentFiles:
    def __init__(self, settings=None, enabled=True):
        self.settings = settings
        self.enabled = enabled
        try:
            data = json.loads(self.settings.value("recentDocuments","[]")) if enabled and settings is not None else []
            self.entries = [entry for entry in data if isinstance(entry,dict)
                            and isinstance(entry.get("path"),str)
                            and type(entry.get("page")) is int and entry["page"]>=0
                            and Path(entry["path"]).is_absolute()][:12]
        except (ValueError,TypeError):
            self.entries = []

    def record(self,path,page):
        path = Path(path)
        if not self.enabled or self.settings is None or not path.is_absolute():
            return
        name = str(path.resolve())
        self.entries = [item for item in self.entries if item["path"].casefold()!=name.casefold()]
        self.entries.insert(0,dict(path=name,page=max(0,int(page))))
        self.entries = self.entries[:12]
        self.settings.setValue("recentDocuments",json.dumps(self.entries))
        self.settings.sync()

    def forget(self,path):
        key = str(Path(path)).casefold()
        self.entries = [item for item in self.entries if item["path"].casefold()!=key]
        self.save()

    def clear(self):
        self.entries = []
        self.save()

    def save(self):
        if self.enabled and self.settings is not None:
            self.settings.setValue("recentDocuments",json.dumps(self.entries))
            self.settings.sync()

    def page(self,path):
        key = str(Path(path).resolve()).casefold()
        return next((row["page"] for row in self.entries if row["path"].casefold()==key),0)


class ToolSearch(QDialog):
    def __init__(self,parent,commands):
        super().__init__(parent)
        self.setWindowTitle("Find a tool")
        self.resize(625,535)
        self.commands = commands
        self.chosen = None
        col = vbox(self,(22,20,22,20),12)
        col.addWidget(label("Find a tool",22,INK,600))
        self.query = QLineEdit()
        self.query.setPlaceholderText("Try OCR, watermark, forms, page numbers…")
        self.query.setClearButtonEnabled(True)
        self.query.setAccessibleName("Search available tools")
        self.query.addAction(icon("Search"),QLineEdit.ActionPosition.LeadingPosition)
        self.query.setMinimumHeight(41)
        self.query.installEventFilter(self)
        col.addWidget(self.query)
        self.result = QListWidget()
        self.result.setStyleSheet(theme.sheet("QListWidget::item{padding:12px 10px;border-radius:7px} QListWidget::item:selected{background:#fbe3e3;color:#0c5845}"))
        self.result.setAccessibleName("Matching tools")
        col.addWidget(self.result,1)
        self.info = label("",13,MUTED)
        self.info.setWordWrap(True)
        col.addWidget(self.info)
        actions = hbox(gap=8)
        actions.addStretch()
        actions.addWidget(button("Close",None,self.reject))
        self.run = button("Open tool","ArrowRight",self.select,style="primary")
        self.run.setDefault(True)
        actions.addWidget(self.run)
        col.addLayout(actions)
        self.query.textChanged.connect(self.filter)
        self.query.returnPressed.connect(self.select)
        self.result.itemDoubleClicked.connect(self.select)
        self.filter()
        self.query.setFocus()

    def filter(self):
        tokens = self.query.text().casefold().split()
        self.result.clear()
        for index,command in enumerate(self.commands):
            haystack = (command.name+" "+command.group+" "+command.keywords).casefold()
            if all(token in haystack for token in tokens):
                entry = QListWidgetItem(command.name+"     ·     "+command.group,self.result)
                entry.setData(Qt.ItemDataRole.UserRole,index)
        count = self.result.count()
        self.run.setEnabled(count>0)
        self.info.setText(f"{count} matching tools. Use Up and Down to choose, then Enter."
                          if count else "No matching tools. Try a different word.")
        if count:
            self.result.setCurrentRow(0)

    def select(self,*_):
        item = self.result.currentItem()
        if item:
            self.chosen = self.commands[item.data(Qt.ItemDataRole.UserRole)]
            self.accept()

    def eventFilter(self,watched,event):
        if watched is self.query and event.type()==QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Up,Qt.Key.Key_Down):
                delta = -1 if event.key()==Qt.Key.Key_Up else 1
                if self.result.count():
                    self.result.setCurrentRow((self.result.currentRow()+delta)%self.result.count())
                return True
        return super().eventFilter(watched,event)


class Workflow:
    def command_catalog(self):
        from canvas import LABELS
        commands = [
            Command("Open PDF","File","file browse",self.choose,False),
            Command("Create blank PDF","File","new empty A4",self.blank,False),
            Command("Create document with page setup","File","new paper landscape portrait A4 A5 letter legal ruled grid",self.create_document,False),
            Command("Merge PDFs","File","combine join",self.merge,False),
            Command("Files to PDF","File","images photo jpg png tiff word docx excel xlsx powerpoint pptx html web text csv markdown create",self.convert,False),
            Command("Scan photos","File","camera phone scanner photo paper document id card aadhaar pan license front back crop straighten shadow clean",self.scan_photos,False),
            Command("Many files","File","batch bulk several lock unlock convert password folder",self.many_files,False),
            Command("Recent documents","File","history reopen",self.recent_menu,False),
            Command("Find text","View","search copy text Ctrl F",self.show_find),
            Command("Find and replace","Edit","change words everywhere swap Ctrl H",self.show_replace),
            Command("Print PDF","File","printer paper Ctrl P",self.print_pdf),
            Command("Save","File","Ctrl S keep",self.save),
            Command("Save as","File","save a copy new name",self.save_as),
            Command("Open backups folder","File","original previous version restore",self.open_backups,False),
            Command("Dark mode","View","light theme night colors",self.toggle_theme,False),
            Command("Full screen","View","F11 expand",lambda:self.showNormal() if self.isFullScreen() else self.showFullScreen(),False),
            Command("Help","Help","guide instructions shortcuts",self.help,False),
        ]
        aliases = {"Flatten copy":"completed fixed static form flatten filled",
                   "Excel tables":"spreadsheet xlsx worksheet workbook table export",
                   "Recognize text":"OCR scan English Hindi searchable",
                   "Convert":"export Word docx PowerPoint pptx slides html markdown txt jpg png images pictures",
                   "Fill form":"fields checkbox fillable form","Private details":"redact hide personal data phone email aadhaar pan card number black out anonymize","Watermark":"draft confidential copy logo stamp background","QR code":"barcode upi payment scan read wifi link","Fill from a list":"excel csv mail merge many people certificates bulk","Page size":"resize scale paper a4 a3 letter legal margin same size","Split":"separate parts bookmarks chapters file size mb","Bookmarks":"headings table of contents outline chapters","Straighten":"deskew crooked tilted scan level upright","Find fields":"scan detect make fillable automatic blank lines boxes printed form",
                   "Number pages":"pagination numbering","Header and footer":"top bottom page number date file name letterhead running title",
                   "Redact":"remove sensitive page content",
                   "Remove password":"unlock decrypt open","Protect PDF":"lock password encrypt",
                   "Fix marks":"flatten permanent lock added items","Stamp":"seal rubber company paid approved date",
                   "Certificate":"digital signature sign DSC token pfx p12 usb","Verify signatures":"check valid validate digital certificate signed trust",
                   "Compare":"difference changes versions diff two files","Tick":"check mark cross dot tick box form fill circle","Link":"hyperlink website url web address email page jump","Sign":"signature initials","Edit":"change text font","Text":"type write",
                   "Compress":"reduce small image quality size limit kb mb upload under","Archive copy":"pdf/a pdfa long term storage iso 19005 court government",
                   "Organize":"arrange reorder page order delete rotate"}
        for group,names in self.groups.items():
            for name in names:
                if name=="Scan photos" or name=="Fill form" and group!="Forms":
                    continue
                action = self.commands[name].click if name in self.commands else lambda key=name:self.select(key)
                def run(section=group,fn=action):
                    self.tab(section)
                    fn()
                commands.append(Command(LABELS.get(name,name),group,(name+" " if name in LABELS else "")+aliases.get(name,""),run))
        return commands

    def tool_search(self):
        dialog = ToolSearch(self,self.command_catalog())
        try:
            if not dialog.exec() or dialog.chosen is None:
                return
            chosen = dialog.chosen
        finally:
            dialog.deleteLater()
        if chosen.document and not self.doc:
            if not self.choose_document_for_tool():
                return
        chosen.action()

    def choose_document_for_tool(self):
        from PySide6.QtWidgets import QFileDialog
        from convert import FILTER
        path = QFileDialog.getOpenFileName(self,"Choose a file for this tool","",FILTER)[0]
        return bool(path and self.open_path(path))

    def remember_document(self):
        if self.doc and self.path and self.path.is_absolute():
            self.recent.record(self.path,self.doc.index)

    def recent_menu(self):
        menu = QMenu(self)
        if not self.recent.entries:
            menu.addAction("No recent documents").setEnabled(False)
        for entry in self.recent.entries:
            path = Path(entry["path"])
            action = menu.addAction(icon("FileText"),path.name)
            action.setToolTip(str(path))
            action.triggered.connect(lambda checked=False,p=path:self.open_path(p))
        menu.exec(self.file_menu_button.mapToGlobal(self.file_menu_button.rect().bottomLeft()))
        menu.deleteLater()

    def create_document(self):
        from studio import Sheet
        from widgets import Swatch,rgb
        from operations import make_document
        dialog=Sheet(self,"New document","Choose the paper and layout for your pages.")
        paper=dialog.choice("Paper",["A4","A5","Letter","Legal"])
        orientation=dialog.choice("Orientation",["Portrait","Landscape"])
        count=dialog.number("Pages",1,1,500)
        layout=dialog.choice("Page layout",["Blank","Ruled","Grid"])
        background=Swatch("#ffffff")
        dialog.form.addRow("Background",background)
        dialog.finish("Create PDF")
        if dialog.exec():
            document=None
            try:
                document=make_document(paper.currentText(),orientation.currentIndex()==1,
                    count.value(),layout.currentText(),rgb(background.color))
                self.start(document,"Untitled.pdf",True)
            except Exception as exc:
                if document is not None:
                    document.close()
                self.error(exc)
        dialog.deleteLater()

    def file_menu(self):
        """The File page replaced the old drop-down menu; this name stays for older callers."""
        self.show_file_page()
