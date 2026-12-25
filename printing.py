"""The print page: every option beside a live preview of the sheets."""
from math import ceil, sqrt

import pymupdf as pdf
from PySide6.QtCore import QMarginsF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPen
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QLineEdit,
    QMessageBox, QProgressDialog, QScrollArea, QSizePolicy, QSpinBox, QWidget)

import theme
from document import page_range
from widgets import INK, MUTED, button, hbox, label, rule, vbox

GRID = {1: (1, 1), 2: (1, 2), 4: (2, 2), 6: (2, 3), 9: (3, 3), 16: (4, 4)}
PAPERS = [("A4", QPageSize.PageSizeId.A4), ("Letter", QPageSize.PageSizeId.Letter), ("Legal", QPageSize.PageSizeId.Legal),
          ("A3", QPageSize.PageSizeId.A3), ("A5", QPageSize.PageSizeId.A5), ("B5", QPageSize.PageSizeId.B5)]
TO_FILE = "Save as a PDF file"
GAP = 8


def pick_pages(count, current, which, custom="", part="all", backwards=False):
    """Page numbers to print, starting at 0."""
    if which == "current":
        pages = [current]
    elif which == "custom":
        pages = page_range(custom, count)
    else:
        pages = list(range(count))
    if part != "all":
        pages = [n for n in pages if n % 2 == (0 if part == "odd" else 1)]
    return pages[::-1] if backwards else pages


def booklet(pages):
    """Two pages a side, so that the folded stack reads in order."""
    pages = list(pages)+[None]*(-len(pages) % 4)
    result, last = [], len(pages)-1
    for n in range(len(pages)//2):
        pair = pages[n], pages[last-n]
        result.append(pair if n % 2 else pair[::-1])
    return result


def fit(size, cell, mode, percent=100, turn=True):
    """Place one page in a cell. Returns (box, quarter turn)."""
    width, height = size
    turned = turn and (width > height) != (cell.width() > cell.height()) and abs(width-height) > 1 and abs(cell.width()-cell.height()) > 1
    if turned:
        width, height = height, width
    scale = min(cell.width()/width, cell.height()/height)
    if mode == "actual":
        scale = 1
    elif mode == "shrink":
        scale = min(1, scale)
    elif mode == "custom":
        scale = percent/100
    box = QRectF(0, 0, width*scale, height*scale)
    box.moveCenter(cell.center())
    return box, 90 if turned else 0


def layout(sizes, pages, paper, margins, style):
    """Arrange pages on sheets. All lengths are points.

    paper is the portrait size and margins what the printer can't reach. Returns (landscape, sheets),
    where a sheet is a list of (page number, cell, box, quarter turn).
    """
    count = 2 if style["booklet"] else style["per_sheet"]
    groups = booklet(pages) if style["booklet"] else [pages[n:n+count] for n in range(0, len(pages), count)]
    wide = sum(sizes[p][0] > sizes[p][1] for p in pages)*2 > len(pages)
    cols, rows = GRID[count]
    if style["booklet"]:
        landscape = True
    elif style["orientation"] == "auto":
        landscape = wide != (cols != rows)
    else:
        landscape = style["orientation"] == "landscape"
    width, height = (paper[1], paper[0]) if landscape else paper
    if landscape and cols != rows:
        cols, rows = rows, cols
    left, top, right, bottom = margins if not landscape else (margins[3], margins[0], margins[1], margins[2])
    edge = style["margin"]
    left, top, right, bottom = (max(v, edge) for v in (left, top, right, bottom))
    if style["scale"] in ("actual", "custom") and count == 1:
        left = top = right = bottom = 0
    room = QRectF(left, top, width-left-right, height-top-bottom)
    gap = 0 if count == 1 else GAP
    w, h = (room.width()-gap*(cols-1))/cols, (room.height()-gap*(rows-1))/rows
    sheets = []
    for group in groups:
        sheet = []
        for n, page in enumerate(group):
            cell = QRectF(room.x()+n % cols*(w+gap), room.y()+n//cols*(h+gap), w, h)
            if page is not None:
                box, turned = fit(sizes[page], cell, style["scale"] if count == 1 else "fit", style["percent"],
                                  style["orientation"] == "auto" and not style["booklet"])
                sheet.append((page, cell, box, turned))
        sheets.append(sheet)
    return landscape, sheets


def draw_sheet(p, doc, sheet, zoom, dpi, style):
    """Paint one sheet. zoom turns points into painter units."""
    for number, cell, box, turned in sheet:
        page = doc[number]
        place = QRectF(box.x()*zoom, box.y()*zoom, box.width()*zoom, box.height()*zoom)
        across = page.rect.height if turned else page.rect.width
        scale = min(dpi/72*box.width()/across, sqrt(36_000_000/max(1, page.rect.get_area())))
        pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale).prerotate(turned), annots=style["marks"],
                              colorspace=pdf.csGRAY if style["gray"] else pdf.csRGB, alpha=False)
        kind = QImage.Format.Format_Grayscale8 if style["gray"] else QImage.Format.Format_RGB888
        p.drawImage(place, QImage(pix.samples_mv, pix.width, pix.height, pix.stride, kind))
        if style["border"]:
            p.setPen(QPen(QColor(110, 110, 110), max(1, .5*zoom)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(place)


class Preview(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog, self.image, self.key = dialog, None, None
        self.setMinimumSize(340, 380)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Print preview")

    def wheelEvent(self, e):
        self.dialog.step(-1 if e.angleDelta().y() > 0 else 1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.color("#e6e6e6")))
        dialog = self.dialog
        if not dialog.sheets:
            p.setPen(QColor(theme.color(MUTED)))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, dialog.problem or "Nothing to print")
            p.end()
            return
        width, height = dialog.paper_size()
        zoom = min((self.width()-44)/width, (self.height()-44)/height)
        area = QRectF((self.width()-width*zoom)/2, (self.height()-height*zoom)/2, width*zoom, height*zoom)
        ratio = self.devicePixelRatioF()
        key = dialog.serial, dialog.at, round(zoom*ratio, 4)
        if self.key != key:
            image = QImage(max(1, round(width*zoom*ratio)), max(1, round(height*zoom*ratio)), QImage.Format.Format_RGB32)
            image.fill(QColor("white"))
            inner = QPainter(image)
            inner.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            draw_sheet(inner, dialog.doc, dialog.sheets[dialog.at], zoom*ratio, 72*zoom*ratio, dialog.style_now)
            inner.end()
            self.image, self.key = image, key
        for spread, alpha in ((5, 10), (2, 22)):
            p.fillRect(area.adjusted(-spread, -spread+2, spread, spread+2), QColor(0, 0, 0, alpha))
        p.drawImage(area, self.image)
        p.end()


class PrintDialog(QDialog):
    """Printer, pages, layout and quality on one page."""
    def __init__(self, window):
        super().__init__(window)
        self.win, self.doc, self.settings = window, window.doc.pdf, window.settings
        self.sizes = [(p.rect.width, p.rect.height) for p in self.doc]
        self.sheets, self.at, self.serial, self.problem, self.landscape, self.edges = [], 0, 0, "", False, (0, 0, 0, 0)
        self.system = False
        self.setWindowTitle("Print")
        self.setSizeGripEnabled(True)
        room = self.screen().availableGeometry()
        self.resize(min(1060, room.width()-40), min(740, room.height()-60))
        outer = hbox(self, (0, 0, 0, 0), 0)
        left = vbox(gap=0)
        self.preview = Preview(self)
        left.addWidget(self.preview, 1)
        row = hbox(gap=6, margins=(12, 8, 12, 8))
        row.addStretch()
        self.back = button("", "ChevronLeft", lambda: self.step(-1), "Previous sheet")
        self.counter = label("", 13, MUTED)
        self.forward = button("", "ChevronRight", lambda: self.step(1), "Next sheet")
        for item in (self.back, self.counter, self.forward):
            row.addWidget(item)
        row.addStretch()
        left.addLayout(row)
        outer.addLayout(left, 1)
        side = QWidget()
        side.setFixedWidth(410)
        col = vbox(side, (20, 16, 14, 14), 10)
        outer.addWidget(side)
        col.addWidget(label("Print", 21, INK, 600))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("options")
        area.setStyleSheet("QScrollArea, QWidget#options {background:transparent}")
        self.form = QFormLayout(inner)
        self.form.setContentsMargins(0, 0, 8, 0)
        self.form.setHorizontalSpacing(14)
        self.form.setVerticalSpacing(9)
        area.setWidget(inner)
        col.addWidget(area, 1)
        self.fields()
        self.summary = label("", 13, MUTED)
        self.summary.setWordWrap(True)
        col.addWidget(self.summary)
        col.addWidget(rule())
        row = hbox(gap=8)
        row.addWidget(button("Windows print…", None, self.use_system, "Use your printer’s own window, with its special settings"))
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.ok = button("Print", "Printer", self.start, style="primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        col.addLayout(row)
        self.timer = QTimer(self, interval=120, singleShot=True)
        self.timer.timeout.connect(self.refresh)
        self.restore()
        self.show_printer()
        self.refresh()

    # Options

    def heading(self, text):
        self.form.addRow(label(text, 14, INK, 600))

    def choice(self, title, items):
        box = QComboBox()
        box.setAccessibleName(title)
        box.setMinimumHeight(33)
        for text, value in items:
            box.addItem(text, value)
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(10)
        box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        box.currentIndexChanged.connect(self.changed)
        self.form.addRow(title, box)
        return box

    def number(self, title, low, high, value, suffix=""):
        box = QSpinBox()
        box.setAccessibleName(title)
        box.setMinimumHeight(33)
        box.setRange(low, high)
        box.setValue(value)
        box.setSuffix(suffix)
        box.valueChanged.connect(self.changed)
        self.form.addRow(title, box)
        return box

    def tick(self, text, on=False, tip=""):
        box = QCheckBox(text)
        box.setChecked(on)
        box.setToolTip(tip)
        box.toggled.connect(self.changed)
        self.form.addRow("", box)
        return box

    def fields(self):
        self.printer = self.choice("Printer", [(n, n) for n in QPrinterInfo.availablePrinterNames()]+[(TO_FILE, None)])
        at = self.printer.findData(QPrinterInfo.defaultPrinterName())
        self.printer.setCurrentIndex(max(0, at))
        self.printer.currentIndexChanged.connect(self.show_printer)
        self.copies = self.number("Copies", 1, 999, 1)
        self.collate = self.tick("Keep each copy together", True, "Prints 1, 2, 3 and then 1, 2, 3 again")
        self.heading("Pages")
        self.which = self.choice("Print", [(f"All {len(self.doc)} pages" if len(self.doc) > 1 else "All pages", "all"),
                                           (f"Current page ({self.win.doc.index+1})", "current"), ("Choose pages", "custom")])
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("For example 1, 3-5")
        self.custom.setAccessibleName("Pages to print")
        self.custom.setMinimumHeight(33)
        self.custom.textChanged.connect(self.changed)
        self.form.addRow("", self.custom)
        self.part = self.choice("Only", [("Odd and even pages", "all"), ("Odd pages", "odd"), ("Even pages", "even")])
        self.backwards = self.tick("Last page first")
        self.heading("Paper")
        self.paper = self.choice("Size", [])
        self.orientation = self.choice("Direction", [("Automatic", "auto"), ("Portrait", "portrait"), ("Landscape", "landscape")])
        self.sides = self.choice("Sides", [("One side", "one"), ("Both sides, turn on the long edge", "long"), ("Both sides, turn on the short edge", "short")])
        self.margin = self.number("Margin", 0, 60, 5, " mm")
        self.heading("Layout")
        self.per_sheet = self.choice("Pages per sheet", [("1", 1), ("2", 2), ("4", 4), ("6", 6), ("9", 9), ("16", 16), ("Booklet to fold", 0)])
        self.scale = self.choice("Page size", [("Fit to the paper", "fit"), ("Actual size", "actual"), ("Shrink only if too large", "shrink"), ("Custom", "custom")])
        self.percent = self.number("Scale", 10, 400, 100, " %")
        self.border = self.tick("Draw a line around each page")
        self.heading("Look")
        self.color = self.choice("Color", [("Color", "color"), ("Black and white", "gray")])
        self.quality = self.choice("Quality", [("Draft, fastest", 150), ("Normal", 300), ("High", 600)])
        self.quality.setCurrentIndex(1)
        self.marks = self.tick("Comments and added items", True, "Turn off to print only the original page. Signatures and text you added are left out too")

    def show_printer(self):
        """List the paper and abilities of the chosen printer."""
        name = self.printer.currentData()
        info = QPrinterInfo.printerInfo(name) if name else None
        before = self.paper.currentText() or self.saved.get("paper", "")
        self.paper.blockSignals(True)
        self.paper.clear()
        sizes = info.supportedPageSizes() if info and not info.isNull() else []
        if sizes:
            names = set()
            for size in sorted(sizes, key=lambda s: [p[1] for p in PAPERS].index(s.id()) if s.id() in [p[1] for p in PAPERS] else 99):
                if size.isValid() and size.name() not in names:
                    names.add(size.name())
                    self.paper.addItem(size.name(), size)
        else:
            for title, key in PAPERS:
                self.paper.addItem(title, QPageSize(key))
        at = self.paper.findText(before)
        if at < 0:
            # The paper that matches the document.
            page = sorted(self.sizes[self.win.doc.index])
            for n in range(self.paper.count()):
                size = self.paper.itemData(n).size(QPageSize.Unit.Point)
                if all(abs(a-b) < 9 for a, b in zip(page, sorted((size.width(), size.height())))):
                    at = n
                    break
        if at < 0 and info and sizes:
            at = self.paper.findText(info.defaultPageSize().name())
        self.paper.setCurrentIndex(max(0, at))
        self.paper.blockSignals(False)
        modes = info.supportedDuplexModes() if info else [QPrinter.DuplexMode.DuplexLongSide]
        both = any(m in modes for m in (QPrinter.DuplexMode.DuplexAuto, QPrinter.DuplexMode.DuplexLongSide, QPrinter.DuplexMode.DuplexShortSide)) and bool(name)
        self.sides.setEnabled(both)
        self.sides.setToolTip("" if both else "This printer can’t turn the paper over by itself. Print odd pages, then even pages")
        self.copies.setEnabled(bool(name))
        # Most printers can't reach the edge of the paper.
        self.edges = (0, 0, 0, 0)
        if name:
            least = QPrinter(info).pageLayout().minimumMargins()
            unit = {QPageLayout.Unit.Millimeter: 72/25.4, QPageLayout.Unit.Inch: 72}.get(QPrinter(info).pageLayout().units(), 1)
            self.edges = tuple(v*unit for v in (least.left(), least.top(), least.right(), least.bottom()))
        self.ok.setText("  Print" if name else "  Save…")
        self.changed()

    def restore(self):
        import json
        try:
            self.saved = json.loads(self.settings.value("printOptions", "{}"))
        except ValueError:
            self.saved = {}
        for key in ("orientation", "sides", "per_sheet", "scale", "color", "quality"):
            box = getattr(self, key)
            at = box.findData(self.saved.get(key, box.currentData()))
            box.setCurrentIndex(max(0, at))
        at = self.printer.findText(self.saved.get("printer", ""))
        if at >= 0:
            self.printer.setCurrentIndex(at)
        self.percent.setValue(int(self.saved.get("percent", 100)))
        self.margin.setValue(int(self.saved.get("margin", 5)))
        self.border.setChecked(bool(self.saved.get("border", False)))

    def remember(self):
        import json
        values = {key: getattr(self, key).currentData() for key in ("orientation", "sides", "per_sheet", "scale", "color", "quality")}
        values.update(printer=self.printer.currentText(), paper=self.paper.currentText(), percent=self.percent.value(),
                      margin=self.margin.value(), border=self.border.isChecked())
        self.settings.setValue("printOptions", json.dumps(values))

    def changed(self, *_):
        if hasattr(self, "timer"):
            self.timer.start()

    def style_of(self):
        per = self.per_sheet.currentData()
        return dict(per_sheet=per or 2, booklet=per == 0, orientation=self.orientation.currentData(), scale=self.scale.currentData(),
                    percent=self.percent.value(), margin=self.margin.value()*72/25.4, border=self.border.isChecked(),
                    gray=self.color.currentData() == "gray", marks=self.marks.isChecked())

    def paper_portrait(self):
        size = self.paper.currentData().size(QPageSize.Unit.Point)
        return min(size.width(), size.height()), max(size.width(), size.height())

    def paper_size(self):
        width, height = self.paper_portrait()
        return (height, width) if self.landscape else (width, height)

    def refresh(self):
        self.timer.stop()
        per = self.per_sheet.currentData()
        self.form.setRowVisible(self.custom, self.which.currentData() == "custom")
        self.form.setRowVisible(self.scale, per == 1)
        self.form.setRowVisible(self.percent, per == 1 and self.scale.currentData() == "custom")
        self.form.setRowVisible(self.collate, self.copies.value() > 1 and self.copies.isEnabled())
        self.orientation.setEnabled(per != 0)
        self.style_now, self.problem = self.style_of(), ""
        try:
            pages = pick_pages(len(self.doc), self.win.doc.index, self.which.currentData(), self.custom.text(), self.part.currentData(), self.backwards.isChecked() and per != 0)
            if not pages:
                raise ValueError("No pages match these choices.")
            self.landscape, self.sheets = layout(self.sizes, pages, self.paper_portrait(), self.edges, self.style_now)
        except ValueError as exc:
            self.sheets, self.problem, pages = [], str(exc), []
        self.at = min(self.at, max(0, len(self.sheets)-1))
        self.serial += 1
        faces, copies = len(self.sheets), self.copies.value() if self.copies.isEnabled() else 1
        paper = ceil(faces/2) if self.double() else faces
        self.summary.setText(f"{len(pages)} page{'s' if len(pages) != 1 else ''} on {paper*copies} sheet{'s' if paper*copies != 1 else ''} of paper" if faces else "")
        if per == 0 and faces and not self.double():
            self.summary.setText(self.summary.text()+". A booklet needs both sides, turning on the short edge.")
        self.ok.setEnabled(bool(faces))
        self.show_sheet()

    def double(self):
        return self.sides.isEnabled() and self.sides.currentData() != "one"

    def step(self, amount):
        self.at = min(max(0, self.at+amount), max(0, len(self.sheets)-1))
        self.show_sheet()

    def show_sheet(self):
        self.counter.setText(f"Side {self.at+1} of {len(self.sheets)}" if self.sheets else "")
        self.back.setEnabled(self.at > 0)
        self.forward.setEnabled(self.at < len(self.sheets)-1)
        self.preview.update()

    # Printing

    def use_system(self):
        self.system = True
        self.accept()

    def make_printer(self, path=None):
        name = self.printer.currentData()
        printer = QPrinter(QPrinterInfo.printerInfo(name), QPrinter.PrinterMode.HighResolution) if name else QPrinter(QPrinter.PrinterMode.HighResolution)
        if path:
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(path))
        printer.setDocName(self.win.path.name)
        printer.setResolution(max(printer.resolution(), 300) if name else 600)
        printer.setFullPage(True)
        turned = QPageLayout.Orientation.Landscape if self.landscape else QPageLayout.Orientation.Portrait
        printer.setPageLayout(QPageLayout(self.paper.currentData(), turned, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point))
        printer.setFullPage(True)
        printer.setColorMode(QPrinter.ColorMode.GrayScale if self.style_now["gray"] else QPrinter.ColorMode.Color)
        if name and self.sides.isEnabled():
            printer.setDuplex({"one": QPrinter.DuplexMode.DuplexNone, "long": QPrinter.DuplexMode.DuplexLongSide,
                               "short": QPrinter.DuplexMode.DuplexShortSide}[self.sides.currentData()])
        return printer

    def order(self, printer):
        """Sheets in printing order, repeating them when the printer can't make copies itself."""
        copies = self.copies.value() if self.copies.isEnabled() else 1
        if copies > 1 and printer.supportsMultipleCopies():
            printer.setCopyCount(copies)
            printer.setCollateCopies(self.collate.isChecked())
            copies = 1
        # With both sides printed, a copy must not start on the back of the one before.
        faces = self.sheets+[[]] if copies > 1 and self.double() and len(self.sheets) % 2 else self.sheets
        if self.collate.isChecked() or self.double():
            return faces*copies
        return [sheet for sheet in faces for _ in range(copies)]

    def start(self):
        if self.timer.isActive():
            self.refresh()
        if not self.sheets:
            return
        path = None
        if self.printer.currentData() is None:
            path = self.win.destination(self.win.path.with_name(self.win.path.stem+" - print.pdf"))
            if not path:
                return
        if self.run(path):
            self.remember()
            self.accept()

    def run(self, path=None):
        progress = QProgressDialog("Preparing pages…", "Cancel", 0, 100, self)
        progress.setWindowTitle("Print")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(500)
        progress.setAutoReset(False)
        painter, printer = QPainter(), None
        try:
            printer = self.make_printer(path)
            order = self.order(printer)
            progress.setMaximum(len(order))
            if not painter.begin(printer):
                raise RuntimeError("The file could not be written. Is it open in another program?" if path else "The printer could not start the print job. Check that it is switched on and connected.")
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            for n, sheet in enumerate(order):
                progress.setLabelText(f"Preparing sheet side {n+1} of {len(order)}")
                progress.setValue(n)
                QApplication.processEvents()
                if progress.wasCanceled():
                    printer.abort()
                    return False
                if n and not printer.newPage():
                    raise RuntimeError("The printer could not start a new page.")
                draw_sheet(painter, self.doc, sheet, printer.resolution()/72, self.quality.currentData(), self.style_now)
            if not painter.end():
                raise RuntimeError("The print job could not be finished.")
            return True
        except Exception as exc:
            if printer:
                printer.abort()
            QMessageBox.warning(self, "Print", str(exc))
            return False
        finally:
            if painter.isActive():
                painter.end()
            progress.close()
            progress.deleteLater()
