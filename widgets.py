"""Shared desktop widgets and the start screen."""
from pathlib import Path
from functools import lru_cache
from datetime import datetime
import json

from PySide6.QtCore import Qt, QSize, QRectF, QPointF, QByteArray, QBuffer, QIODevice, Signal
from PySide6.QtGui import (QIcon, QPixmap, QPainter, QColor, QFont, QPen,
                           QImage, QFontMetrics)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QWidget, QFrame, QLabel, QPushButton, QVBoxLayout,
    QHBoxLayout, QSizePolicy, QDialog, QColorDialog, QComboBox,
    QCheckBox, QLineEdit, QSpinBox, QDoubleSpinBox, QTabWidget, QFileDialog, QMessageBox)

from document import page_range
import photos
import theme

ASSETS = Path(__file__).resolve().parent / "assets"
ICONS = json.loads((ASSETS / "icons.json").read_text())
BLUE, INK, MUTED = "#c62828", "#1f2328", "#5f6368"     # BLUE is the accent, now the logo red.
CENTER = Qt.AlignmentFlag.AlignCenter
HAND = Qt.CursorShape.PointingHandCursor
LEFT = Qt.MouseButton.LeftButton
STYLE = """
QWidget {color:#1f2328; font: 14px 'Segoe UI';}
QMainWindow, QWidget#home {background:#f3f3f3}
QDialog, QMessageBox, QFrame#paper, QWidget#bar {background:white}
QLabel {background: transparent}
QToolTip {padding:5px; background:#2b2b2b; color:white; border:0}
QPushButton {background:transparent; border:1px solid transparent; border-radius:7px;
             padding:6px 10px; font-weight:500;}
QPushButton:hover {background:#f5f5f5;}
QPushButton:pressed {background:#f5cccc}
QPushButton:checked {background:#fbe3e3; color:#b71c1c; font-weight:600}
QPushButton:disabled {color:#a6a6a6}
QPushButton:focus, QPushButton#outline:focus {border:1px solid #e05252}
QPushButton#outline {background:white; border:1px solid #d4d4d4}
QPushButton#outline:hover {background:#fdf1f1; border-color:#e57373}
QPushButton#primary {color:white; background:#c52727; font-weight:600; padding:7px 18px}
QPushButton#primary:hover {background:#a51d1d}
QPushButton#primary:pressed {background:#8a1919}
QPushButton#primary:disabled {background:#e6a1a1}
QFrame#rule {background:#e2e2e2}
QLineEdit,QPlainTextEdit,QComboBox,QSpinBox,QDoubleSpinBox {
    background:white; border:1px solid #cdcdcd; padding:5px; border-radius:5px;
    selection-background-color:#c62828; selection-color:white;}
QPlainTextEdit:focus,QLineEdit:focus {border-color:#d43a3a}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
    border:none; background:#fafafa; width:18px; margin-right:2px}
QSpinBox::up-button, QDoubleSpinBox::up-button {margin-top:2px}
QSpinBox::down-button, QDoubleSpinBox::down-button {margin-bottom:2px}
QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {image:url("@ASSETS@/up.svg");width:10px;height:10px}
QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {image:url("@ASSETS@/down.svg");width:10px;height:10px}
QComboBox::drop-down { border:0; width:22px; }
QComboBox::down-arrow {image:url("@ASSETS@/down.svg");width:11px;height:11px}
QMenu {background:white; padding:5px; border:1px solid #d9d9d9}
QMenu::item {padding:8px 24px 8px 12px; border-radius:5px}
QMenu::item:selected {background:#fdecec; color:#a61f1f}
QMenu::separator {height:1px; background:#e6e6e6; margin:5px}
QTabWidget::pane {border:0}
QTabBar::tab {background:transparent; color:#5f6368; padding:8px 18px; border-bottom:2px solid transparent; font-weight:500}
QTabBar::tab:selected {color:#c62828; border-bottom:2px solid #c62828}
QTabBar::tab:hover {color:#1f2328}
QPushButton#sidetab {background:transparent; border:0; border-bottom:2px solid transparent; border-radius:0; padding:6px 7px; color:#5f6368; font-size:13px; font-weight:500}
QPushButton#sidetab:hover {color:#1f2328}
QPushButton#sidetab:checked {color:#b71c1c; border-bottom:2px solid #c62828; font-weight:600}
QTreeWidget#bookmarks {border:0; font-size:13px; outline:0}
QTreeWidget#bookmarks::item {padding:6px 2px; border-radius:6px}
QTreeWidget#bookmarks::item:hover {background:#f5f5f5}
QTreeWidget#bookmarks::item:selected {background:#fbe3e3; color:#1f2328}
QListWidget#files {border:0; font-size:13px}
QListWidget#files::item {padding:6px 2px; border-radius:6px}
QListWidget#files::item:hover {background:#f5f5f5}
QListWidget#files::item:selected {background:#fbe3e3; color:#1f2328}
QLineEdit#searchbox {border:1px solid #e0e0e0; border-radius:8px; padding:5px 8px; background:#fafafa; font-size:13px}
QLineEdit#searchbox:focus {border:1px solid #c62828; background:#ffffff}
QSlider#zoom::groove:horizontal {height:4px; background:#d4d4d4; border-radius:2px}
QSlider#zoom::sub-page:horizontal {background:#e05252; border-radius:2px}
QSlider#zoom::handle:horizontal {background:#ffffff; border:2px solid #c62828; width:10px; height:10px; margin:-5px 0; border-radius:7px}
QTabBar#files::tab {background:transparent; color:#5f6368; padding:7px 6px 7px 13px; margin:0 2px; border:1px solid transparent; border-radius:8px; max-width:210px; min-width:70px}
QTabBar#files::tab:selected {background:#fbe3e3; color:#1f2328; font-weight:600}
QTabBar#files[idle="true"]::tab:selected {background:transparent; color:#5f6368; font-weight:500}
QTabBar#files::tab:hover:!selected {background:#f3f3f3}
QFrame#options {background:white; border:1px solid #d4d4d4; border-radius:12px}
QScrollArea, QListWidget {border:0}
QScrollBar:vertical {background:transparent; width:11px}
QScrollBar:horizontal {background:transparent; height:11px}
QScrollBar::handle {background:#c2c2c2; border-radius:4px; min-height:25px; min-width:25px; margin:2px}
QScrollBar::add-line,QScrollBar::sub-line {width:0; height:0}
QScrollBar::add-page,QScrollBar::sub-page {background:transparent}
""".replace("@ASSETS@",ASSETS.as_posix())


def svg(data, n=24):
    pix = QPixmap(n*2, n*2)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    QSvgRenderer(QByteArray(data)).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return pix


def icon(name, color="#45484c", size=19):
    return drawn_icon(name, theme.color(color), size)


@lru_cache(maxsize=2048)
def drawn_icon(name, color, size):
    """Icons are drawn once for each colour and size, then reused."""
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'fill="none" stroke="{color}" stroke-width="1.85" stroke-linecap="round" '
            f'stroke-linejoin="round">{ICONS[name]}</svg>')
    return QIcon(svg(data.encode(), size))


def layout(box, parent=None, margins=(0,0,0,0), gap=0):
    row = box(parent)
    row.setContentsMargins(*margins)
    row.setSpacing(gap)
    return row


def hbox(*args, **kwargs):
    return layout(QHBoxLayout, *args, **kwargs)


def vbox(*args, **kwargs):
    return layout(QVBoxLayout, *args, **kwargs)


def label(text, size=14, color=INK, weight=400, fixed=False):
    """Create a label. Fixed colors ignore dark mode, for text on a colored panel."""
    color = color if fixed else theme.color(color)
    obj = QLabel(text)
    obj.setTextFormat(Qt.TextFormat.PlainText)
    obj.setStyleSheet(f"color:{color};font-size:{size}px;font-weight:{weight};")
    return obj


def button(text, name, action, tip="", style="", size=18):
    obj = QPushButton(("  " if name and text else "") + text)
    obj.setObjectName(style)
    if name:
        obj.setIcon(icon(name, "white" if style=="primary" else "#45484c", size))
        obj.setIconSize(QSize(size,size))
    if not text:
        obj.setFixedSize(34,34)
        obj.setStyleSheet("padding:0")
    else:
        obj.setMinimumHeight(35)
    obj.setCursor(HAND)
    obj.setToolTip(tip)
    obj.setAccessibleName(text or tip)
    if action:
        obj.clicked.connect(lambda: action())
    obj.setAutoDefault(False)
    return obj


def rule(vertical=False):
    frame = QFrame()
    frame.setObjectName("rule")
    if vertical:
        frame.setFixedSize(1,23)
    else:
        frame.setFixedHeight(1)
    return frame


def rgb(color):
    return tuple(QColor(color).getRgbF()[:3])


def png_bytes(image):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("The image could not be converted.")
    return bytes(buffer.data())


def load_image(path):
    return photos.packed(path)


class Hero(QWidget):
    """The start banner: open or start a file on the left, a place to drop files on the right."""

    def __init__(self, open_file, new_file=None):
        super().__init__()
        self.setFixedHeight(212)
        self.active = False
        col = vbox(self, (44,16,0,16))
        col.addStretch()
        col.addWidget(label("Open a PDF", 30, INK, 700))
        col.addSpacing(8)
        col.addWidget(label("Edit, sign, fill, convert and protect your files.\nWord, Excel and photos become a PDF for you.", 15, MUTED, 400))
        col.addSpacing(18)
        row = hbox(gap=12)
        btn = button("Choose a file", "FolderOpen", open_file, "Open a file  (Ctrl+O)", "primary", 21)
        btn.setFixedSize(172,46)
        btn.setStyleSheet("font-size:16px;border-radius:9px")
        row.addWidget(btn)
        if new_file:
            blank = button("New PDF", "FilePlus", new_file, "Start an empty PDF  (Ctrl+N)", "outline", 19)
            blank.setFixedHeight(46)
            blank.setStyleSheet("font-size:15px;border-radius:9px;padding:0 18px")
            row.addWidget(blank)
        row.addSpacing(4)
        row.addWidget(label("Ctrl + O", 13, MUTED, 500))
        row.addStretch()
        col.addLayout(row)
        col.addStretch()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(theme.color("#ffffff")))
        p.setPen(QPen(QColor(theme.color(theme.RED if self.active else "#e0e0e0")), 2 if self.active else 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),18,18)
        # A thin red band on the left, the colour of the logo.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.color(theme.RED)))
        p.drawRoundedRect(QRectF(1,1,8,self.height()-2),4,4)
        # The drop area.
        w = min(self.width()*.38, 380)
        zone = QRectF(self.width()-w-22, 22, w, self.height()-44)
        if zone.left() > 520:
            p.setBrush(QColor(theme.color("#fbe3e3" if self.active else "#fdf1f1")))
            p.setPen(QPen(QColor(theme.color(theme.RED if self.active else "#e6a1a1")), 1.6, Qt.PenStyle.DashLine))
            p.drawRoundedRect(zone, 14, 14)
            size = 46
            art = icon("FileDown" if self.active else "FileText", theme.color(theme.RED), size).pixmap(size, size)
            p.drawPixmap(QPointF(zone.center().x()-size/2, zone.top()+zone.height()*.22), art)
            p.setPen(QColor(theme.color(INK)))
            font = p.font()
            font.setPixelSize(15)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            text = QRectF(zone.left(), zone.top()+zone.height()*.22+size+10, zone.width(), 24)
            p.drawText(text, Qt.AlignmentFlag.AlignHCenter, "Let go to open" if self.active else "Drop files here")
            font.setPixelSize(12)
            font.setWeight(QFont.Weight.Normal)
            p.setFont(font)
            p.setPen(QColor(theme.color(MUTED)))
            p.drawText(text.translated(0, 24), Qt.AlignmentFlag.AlignHCenter, "PDF, Word, Excel, pictures and more")
        p.end()


class Card(QPushButton):
    """A clickable tile with an icon, title and short description."""
    def __init__(self, title, detail, glyph, color, tint, action, height=66):
        super().__init__()
        self.setCursor(HAND)
        self.setAccessibleName(title)
        self.setAccessibleDescription(detail)
        self.clicked.connect(lambda: action())
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.setStyleSheet(theme.sheet("""
          QPushButton {background:white;border:1px solid #e0e0e0;border-radius:12px}
          QPushButton:hover,QPushButton:focus {border-color:#e57373;background:#fafafa}
          QPushButton:pressed {background:#fbeaea}
        """))
        row = hbox(self,(12,8,12,8),11)
        tile = QLabel()
        tile.setPixmap(icon(glyph,color,21).pixmap(21,21))
        tile.setAlignment(CENTER)
        tile.setFixedSize(40,40)
        tile.setStyleSheet(f"background:{theme.color(tint)};border-radius:11px")
        row.addWidget(tile)
        col = vbox(gap=1)
        row.addLayout(col,1)
        col.addStretch()
        self.title = label(title,14,INK,600)
        self.detail = label(detail,12,MUTED)
        for item in (self.title,self.detail):
            # Long file names shorten instead of widening the window.
            item.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
            col.addWidget(item)
        col.addStretch()
        for obj in self.findChildren(QLabel):
            obj.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.texts = title,detail

    def resizeEvent(self,e):
        super().resizeEvent(e)
        room = self.width()-12-40-11-14
        for item,text,mode in ((self.title,self.texts[0],Qt.TextElideMode.ElideRight),
                               (self.detail,self.texts[1],Qt.TextElideMode.ElideMiddle)):
            item.ensurePolished()
            item.setText(item.fontMetrics().elidedText(text,mode,room))


class Home(QWidget):
    """Start screen: open a file, continue a recent one, or start from a task."""
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.setObjectName("home")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
        outer = hbox(self, (28,22,28,0))
        block = QWidget()
        block.setMaximumWidth(1080)
        outer.addWidget(block)
        col = vbox(block)
        self.hero = Hero(window.choose, window.blank)
        col.addWidget(self.hero)
        col.addSpacing(20)
        columns = hbox(gap=24)
        col.addLayout(columns)
        left = vbox(gap=9)
        columns.addLayout(left,2)
        recent_header = hbox()
        recent_header.addWidget(label("Recent files",17,INK,600))
        recent_header.addStretch()
        self.mobile = button("Mobile app","QrCode",window.mobile_app,"Scan to install on Android or iPhone")
        recent_header.addWidget(self.mobile)
        left.addLayout(recent_header)
        self.recent = vbox(gap=8)
        left.addLayout(self.recent)
        left.addStretch()
        right = vbox(gap=9)
        columns.addLayout(right,3)
        heading = hbox()
        heading.addWidget(label("What do you want to do?",17,INK,600))
        heading.addStretch()
        many = button("Many files at once…","Files",window.many_files,"Lock, unlock or convert several files together")
        many.setFixedHeight(24)
        many.setStyleSheet("padding:0 6px")
        heading.addWidget(many)
        right.addLayout(heading)
        tasks = [
            ("Merge PDFs","Combine files into one","Files","#8145ce","#f2eaff",window.merge),
            ("Split PDF","Save pages separately","Scissors","#cc5920","#fff0df",lambda:window.choose("split")),
            ("Files to PDF","From Word, Excel, photos and more","Images","#018974","#dff7ef",window.convert),
            ("Convert PDF","To Word, Excel, slides or images","FileOutput","#14749f","#e0f5ff",lambda:window.choose("convert")),
            ("Fill and sign","Type in forms, add a signature","Signature","#355be8","#eaf0ff",lambda:window.choose("sign")),
            ("Lock or unlock PDF","Add or remove a password","LockKeyhole","#c84468","#ffebf1",lambda:window.choose("protect")),
            ("Read a scan","Make scanned text searchable","ScanText","#067867","#ddf6ef",lambda:window.choose("ocr")),
            ("Compress PDF","Make the file smaller","Shrink","#8150be","#f1eaff",lambda:window.choose("compress")),
            ("Organize pages","Reorder, rotate or delete","Grid2x2","#3856be","#e8eeff",lambda:window.choose("organize")),
            ("Scan photos","Paper or cards to clean pages","ScanLine","#b4541a","#ffeedd",window.scan_photos)]
        for i in range(0,len(tasks),2):
            row = hbox(gap=9)
            for task in tasks[i:i+2]:
                row.addWidget(Card(*task),1)
            right.addLayout(row)
        right.addStretch()
        col.addStretch()
        privacy = hbox(margins=(0,14,0,12),gap=7)
        privacy.addStretch()
        lock = QLabel()
        lock.setPixmap(icon("LockKeyhole","#80868b",15).pixmap(15,15))
        privacy.addWidget(lock)
        privacy.addWidget(label("Your files stay on this computer.",13,"#5f6368"))
        privacy.addStretch()
        self.updates = button("Check for updates","FileDown",window.check_updates,
                              "Check GitHub and install verified updates for next launch")
        privacy.addWidget(self.updates)
        col.addLayout(privacy)
        self.refresh()

    def refresh(self):
        while self.recent.count():
            item = self.recent.takeAt(0).widget()
            if item:
                item.hide()
                item.deleteLater()
        shown = 0
        for entry in self.window_.recent.entries:
            path = Path(entry["path"])
            if shown==5:
                break
            if path.exists():
                card = Card(path.name,str(path.parent),"FileText","#da3037","#ffecec",
                            lambda p=path:self.window_.open_path(p))
                card.setToolTip(str(path))
                self.recent.addWidget(card)
                shown += 1
        if not shown:
            empty = label("No files yet\n\nPDFs you open will appear here, ready to continue on the page where you stopped.",13,MUTED)
            empty.setWordWrap(True)
            empty.setAlignment(CENTER)
            empty.setMinimumHeight(148)
            empty.setStyleSheet(theme.sheet("QLabel{background:#ffffff;color:#5f6368;border:1px dashed #c2c2c2;border-radius:12px;padding:16px 26px;font-size:13px}"))
            self.recent.addWidget(empty)


class Swatch(QPushButton):
    picked = Signal()
    def __init__(self, color):
        super().__init__()
        self.setFixedSize(32,32)
        self.setToolTip("Choose color")
        self.setAccessibleName("Choose color")
        self.setCursor(HAND)
        self.set_color(color)
        self.clicked.connect(self.choose)

    def set_color(self, color):
        self.color = QColor(color).name()
        self.setStyleSheet(f"background:{self.color};border:5px solid {'#5f5f5f' if theme.mode=='dark' else '#ececec'};border-radius:16px;padding:0")

    def choose(self):
        chosen = QColorDialog.getColor(QColor(self.color), self, "Choose color",
                                       QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if chosen.isValid():
            self.set_color(chosen.name())
            self.picked.emit()


class Pad(QWidget):
    changed = Signal(bool)
    def __init__(self):
        super().__init__()
        self.setFixedSize(530,205)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.strokes = []
        self.color = "#142a63"

    def clear(self):
        self.strokes.clear()
        self.changed.emit(False)
        self.update()

    def mousePressEvent(self,e):
        if e.button() == LEFT:
            self.strokes.append([e.position()])

    def mouseMoveEvent(self,e):
        if self.strokes and e.buttons() & LEFT:
            self.strokes[-1].append(e.position())
            self.changed.emit(True)
            self.update()

    def ink(self,p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(self.color),2.8,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        for stroke in self.strokes:
            if len(stroke)>1:
                p.drawPolyline(stroke)

    def paintEvent(self,e):
        p = QPainter(self)
        p.fillRect(self.rect(),QColor("#f5f5f5"))
        p.setPen(QPen(QColor("#cfcfcf"),1,Qt.PenStyle.DashLine))
        p.drawLine(25,150,505,150)
        self.ink(p)
        p.end()

    def export(self):
        image = QImage(self.size()*3,QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.scale(3,3)
        self.ink(p)
        p.end()
        points = [pt for stroke in self.strokes for pt in stroke]
        xs, ys = [v.x() for v in points], [v.y() for v in points]
        box = QRectF(QPointF(min(xs),min(ys))*3,QPointF(max(xs),max(ys))*3)
        return png_bytes(image.copy(box.adjusted(-7,-7,7,7).toAlignedRect().intersected(image.rect())))


def typed_signature(text):
    """Write a name in a handwriting font as a transparent picture."""
    font = QFont("Segoe Script")
    font.setStyleHint(QFont.StyleHint.Cursive)
    font.setPixelSize(150)
    size = QFontMetrics(font).boundingRect(text).size()
    image = QImage(size.width()+90,size.height()+50,QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(font)
    p.setPen(QColor("#142a63"))
    p.drawText(image.rect(),CENTER,text)
    p.end()
    return png_bytes(image)


def photo_signature(path):
    """Load a signature picture and make its white paper transparent."""
    image = QImage.fromData(load_image(path))
    if max(image.width(),image.height())>1400:
        image = image.scaled(1400,1400,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
    if not image.hasAlphaChannel():
        image = image.convertToFormat(QImage.Format.Format_ARGB32)
        gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
        rows = [bytes(gray.constScanLine(y))[:gray.width()] for y in range(gray.height())]
        # The brightest common tone is the paper. Anything close to it fades out.
        counts = [0]*256
        for row in rows:
            for value in row[::5]:
                counts[value] += 1
        paper = max(range(110,256),key=lambda v:counts[v])
        fade = bytes(max(0,min(255,round((paper-18-v)*255/70))) for v in range(256))
        mask = QImage(gray.width(),gray.height(),QImage.Format.Format_Alpha8)
        for y,row in enumerate(rows):
            mask.scanLine(y)[:len(row)] = row.translate(fade)
        image.setAlphaChannel(mask)
    return png_bytes(image)


def with_details(data, lines):
    """Add small printed lines, such as a name and date, under a signature picture."""
    lines = [line for line in lines if line]
    if not lines:
        return data
    image = QImage.fromData(data)
    # Signatures are placed about 150 points wide, so this prints at about 8 points.
    width = max(image.width(),500)
    font = QFont("Arial")
    font.setPixelSize(max(8,round(width*8/150)))
    widest = max(QFontMetrics(font).horizontalAdvance(line) for line in lines)
    if widest>width:
        font.setPixelSize(max(6,int(font.pixelSize()*width/widest)))
    row = round(font.pixelSize()*1.3)
    result = QImage(width,image.height()+row*len(lines)+4,QImage.Format.Format_ARGB32)
    result.fill(Qt.GlobalColor.transparent)
    p = QPainter(result)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.drawImage((width-image.width())//2,0,image)
    p.setFont(font)
    p.setPen(QColor("#1f2328"))
    for i,line in enumerate(lines):
        p.drawText(0,image.height()+4+i*row,width,row,CENTER,line)
    p.end()
    return png_bytes(result)


class SignatureDialog(QDialog):
    """Pick a saved signature, or draw, type or load a new one."""
    def __init__(self, parent, folder):
        super().__init__(parent)
        self.folder = Path(folder)
        self.result_data = None
        self.photo = None
        self.settings = getattr(parent,"settings",None)
        self.setWindowTitle("Your signature")
        col = vbox(self,(22,20,22,18),12)
        top = hbox(gap=6)
        top.addWidget(label("Sign with",21,INK,600))
        top.addSpacing(8)
        self.full = button("Signature",None,lambda:self.set_initials(False),style="outline")
        self.short = button("Initials",None,lambda:self.set_initials(True),"A small mark, often placed on every page","outline")
        for item in (self.full,self.short):
            item.setCheckable(True)
            top.addWidget(item)
        top.addStretch()
        col.addLayout(top)
        self.initials = False
        self.saved_title = label("Saved on this computer",13,MUTED,600)
        col.addWidget(self.saved_title)
        self.saved = hbox(gap=8)
        col.addLayout(self.saved)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        col.addWidget(self.tabs)
        draw = QWidget()
        inner = vbox(draw,(0,10,0,0),6)
        self.pad = Pad()
        inner.addWidget(self.pad)
        clear = hbox()
        clear.addWidget(button("Clear","Eraser",self.pad.clear))
        clear.addStretch()
        inner.addLayout(clear)
        self.tabs.addTab(draw,"Draw")
        typed = QWidget()
        inner = vbox(typed,(0,16,0,0),12)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Type your name")
        self.name.setAccessibleName("Your name")
        self.name.setMaxLength(60)
        self.name.setMinimumHeight(38)
        inner.addWidget(self.name)
        self.sample = QLabel()
        self.sample.setAlignment(CENTER)
        self.sample.setFixedHeight(150)
        self.sample.setStyleSheet("background:#f5f5f5;border-radius:8px")
        inner.addWidget(self.sample)
        inner.addStretch()
        self.tabs.addTab(typed,"Type")
        loaded = QWidget()
        inner = vbox(loaded,(0,16,0,0),12)
        inner.addWidget(label("Choose a photo or scan. Only the signature is taken, not the paper around it.",13,MUTED))
        pick = hbox()
        pick.addWidget(button("Choose picture…","ImagePlus",self.load,style="outline"))
        pick.addStretch()
        inner.addLayout(pick)
        self.preview = QLabel()
        self.preview.setAlignment(CENTER)
        self.preview.setFixedHeight(140)
        self.preview.setStyleSheet("background:#f5f5f5;border-radius:8px")
        inner.addWidget(self.preview)
        inner.addStretch()
        self.tabs.addTab(loaded,"Picture")
        self.keep = QCheckBox("Save this signature on this computer for next time")
        col.addWidget(self.keep)
        extra = hbox(gap=10)
        self.dated = QCheckBox("Add today’s date below")
        self.named = QCheckBox("Add name below")
        self.printed = QLineEdit()
        self.printed.setPlaceholderText("Name or title")
        self.printed.setAccessibleName("Name to print below the signature")
        self.printed.setMaxLength(60)
        self.printed.setEnabled(False)
        self.named.toggled.connect(self.printed.setEnabled)
        if self.settings:
            self.dated.setChecked(self.settings.value("signDate","0")=="1")
            self.printed.setText(str(self.settings.value("signName","")))
            self.named.setChecked(self.settings.value("signNamed","0")=="1")
        for item in (self.dated,self.named):
            extra.addWidget(item)
        extra.addWidget(self.printed,1)
        col.addLayout(extra)
        bar = hbox(gap=8)
        bar.addStretch()
        bar.addWidget(button("Cancel",None,self.reject))
        self.use = button("Use signature","Check",self.apply,style="primary")
        self.use.setDefault(True)
        bar.addWidget(self.use)
        col.addLayout(bar)
        self.pad.changed.connect(lambda _:self.update_state())
        self.name.textChanged.connect(self.show_name)
        self.tabs.currentChanged.connect(lambda _:self.update_state())
        self.set_initials(False)
        self.update_state()

    def set_initials(self,short):
        self.initials = short
        self.full.setChecked(not short)
        self.short.setChecked(short)
        self.name.setPlaceholderText("Type your initials" if short else "Type your name")
        self.keep.setText("Save these initials on this computer for next time" if short else "Save this signature on this computer for next time")
        for item in (self.dated,self.named,self.printed):
            item.setVisible(not short)
        self.show_saved()

    def finish(self,data):
        """Use a signature, with the chosen details printed under it."""
        if not self.initials:
            if self.settings:
                self.settings.setValue("signDate","1" if self.dated.isChecked() else "0")
                self.settings.setValue("signNamed","1" if self.named.isChecked() else "0")
                self.settings.setValue("signName",self.printed.text().strip())
                self.settings.sync()
            data = with_details(data,[self.printed.text().strip() if self.named.isChecked() else "",
                                      datetime.now().strftime("%d %b %Y") if self.dated.isChecked() else ""])
        self.result_data = data
        self.accept()

    def show_saved(self):
        while self.saved.count():
            item = self.saved.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        files = [p for p in sorted(self.folder.glob("*.png"),reverse=True)
                 if p.name.startswith("initials-")==self.initials][:4]
        self.saved_title.setVisible(bool(files))
        for path in files:
            tile = QPushButton()
            tile.setFixedSize(116,58)
            tile.setIcon(QIcon(str(path)))
            tile.setIconSize(QSize(100,44))
            tile.setCursor(HAND)
            tile.setAccessibleName("Saved signature")
            tile.setToolTip("Click to use. Right-click to delete.")
            tile.setStyleSheet("QPushButton{background:white;border:1px solid #d6d6d6;border-radius:9px} QPushButton:hover,QPushButton:focus{border:2px solid #d43a3a}")
            tile.clicked.connect(lambda _=False,p=path:self.use_saved(p))
            tile.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tile.customContextMenuRequested.connect(lambda _,p=path:self.delete_saved(p))
            self.saved.addWidget(tile)
        if files:
            self.saved.addStretch()

    def use_saved(self,path):
        self.finish(path.read_bytes())

    def delete_saved(self,path):
        buttons = QMessageBox.StandardButton
        if QMessageBox.question(self,"Delete signature","Delete this saved signature?",
                                buttons.Yes|buttons.No,buttons.No)==buttons.Yes:
            path.unlink(missing_ok=True)
            self.show_saved()

    def show_name(self):
        text = self.name.text().strip()
        self.sample.clear()
        if text:
            pix = QPixmap()
            pix.loadFromData(typed_signature(text))
            self.sample.setPixmap(pix.scaled(480,120,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        self.update_state()

    def load(self):
        path = QFileDialog.getOpenFileName(self,"Choose signature picture","","Images (*.png *.jpg *.jpeg *.bmp *.webp *.heic *.heif)")[0]
        if path:
            try:
                from photo_dialog import from_photo
                data = from_photo(self,path,"signature")
                if not data:
                    return
                self.photo = data
                pix = QPixmap()
                pix.loadFromData(self.photo)
                self.preview.setPixmap(pix.scaled(480,120,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
            except Exception as exc:
                QMessageBox.warning(self,"Signature",str(exc))
        self.update_state()

    def update_state(self):
        self.use.setEnabled([any(len(s)>1 for s in self.pad.strokes),bool(self.name.text().strip()),
                             bool(self.photo)][self.tabs.currentIndex()])

    def apply(self):
        data = [self.pad.export,lambda:typed_signature(self.name.text().strip()),
                lambda:self.photo][self.tabs.currentIndex()]()
        if self.keep.isChecked():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            (self.folder/f"{'initials-' if self.initials else ''}{stamp}.png").write_bytes(data)
        self.finish(data)


class ProtectDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Protect PDF")
        self.setFixedWidth(465)
        col = vbox(self,(24,20,24,18),8)
        col.addWidget(label("Save a protected copy",21,INK,600))
        col.addWidget(label("Keep passwords somewhere safe. The app can’t recover them.",14,MUTED))
        self.password, self.confirm = QLineEdit(), QLineEdit()
        self.full, self.full_confirm = QLineEdit(), QLineEdit()
        self.fields = (self.password, self.confirm, self.full, self.full_confirm)
        def pair(title, first, second):
            heading = label(title,14,INK,600)
            row = hbox(gap=8)
            for field, hint in ((first,"Password"),(second,"Type it again")):
                field.setEchoMode(QLineEdit.EchoMode.Password)
                field.setPlaceholderText(hint)
                field.setAccessibleName(title+": "+hint)
                field.setMinimumHeight(36)
                field.textChanged.connect(self.validate)
                row.addWidget(field)
            return heading, row
        self.opening, row = pair("Password to open",self.password,self.confirm)
        col.addWidget(self.opening)
        col.addLayout(row)
        self.limit = QCheckBox("Limit what readers can do")
        self.limit.toggled.connect(self.show_limits)
        col.addWidget(self.limit)
        self.limits = QWidget()
        inner = vbox(self.limits,(22,0,0,4),7)
        self.printing, self.copying, self.editing = QCheckBox("Allow printing"), QCheckBox("Allow copying text and pictures"), QCheckBox("Allow changes, comments and form filling")
        self.printing.setChecked(True)
        for item in (self.printing,self.copying,self.editing):
            item.toggled.connect(self.validate)
            inner.addWidget(item)
        heading, row = pair("Full-access password",self.full,self.full_confirm)
        inner.addWidget(heading)
        inner.addLayout(row)
        info = label("You need this one to edit the file here or remove the limits. PDF readers are expected to follow limits, but some ignore them.",13,MUTED)
        info.setWordWrap(True)
        inner.addWidget(info)
        col.addWidget(self.limits)
        self.reveal_box = QCheckBox("Show passwords")
        self.reveal_box.toggled.connect(self.reveal)
        col.addWidget(self.reveal_box)
        self.note = label("",13,MUTED)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(36)
        col.addWidget(self.note)
        col.addWidget(rule())
        row = hbox(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel",None,self.reject))
        self.ok = button("Save as…","LockKeyhole",self.accept,style="primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        col.addLayout(row)
        self.show_limits(False)

    def show_limits(self, shown):
        self.limits.setVisible(shown)
        self.opening.setText("Password to open (optional)" if shown else "Password to open")
        self.validate()
        self.adjustSize()

    def reveal(self, shown):
        for field in self.fields:
            field.setEchoMode(QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password)

    def validate(self):
        value, full = self.password.text(), self.full.text()
        limited = self.limit.isChecked()
        valid = False
        if not value.strip() and (value or not limited):
            text = "Choose a long, unique password."
        elif max(len(value.encode("utf-8")),len(full.encode("utf-8"))) > 40:
            text = "Use up to 40 UTF-8 bytes. Some characters use several bytes."
        elif value != self.confirm.text():
            text = "Passwords don’t match." if self.confirm.text() else "Type the password again to confirm."
        elif limited and self.printing.isChecked() and self.copying.isChecked() and self.editing.isChecked():
            text = "Clear at least one box above, or turn the limits off."
        elif limited and not full.strip():
            text = "Choose a full-access password."
        elif limited and full == value:
            text = "Use two different passwords. Otherwise everyone who opens the file has full access."
        elif limited and full != self.full_confirm.text():
            text = "Full-access passwords don’t match." if self.full_confirm.text() else "Type the full-access password again to confirm."
        else:
            valid = True
            text = "Ready. Anyone can open the copy, with these limits." if limited and not value else "Passwords match. The copy will use AES-256."
        self.note.setText(text)
        self.ok.setEnabled(valid)

    def value(self):
        """The chosen protection."""
        import protection
        if not self.limit.isChecked():
            return self.password.text()
        allowed = ((protection.PRINT if self.printing.isChecked() else 0) | (protection.COPY if self.copying.isChecked() else 0)
                   | (protection.EDIT if self.editing.isChecked() else 0))
        return protection.Password(self.full.text(),self.password.text(),allowed)

    def forget(self):
        for field in self.fields:
            field.clear()


class ExportDialog(QDialog):
    def __init__(self, parent, split, preset=None):
        super().__init__(parent)
        self.setWindowTitle("Split PDF" if split else "Convert PDF")
        self.setFixedWidth(465)
        self.count = len(parent.doc.pdf)
        self.protected = bool(parent.doc.password)
        col = vbox(self,(24,22,24,20),12)
        col.addWidget(label(self.windowTitle(),21,INK,600))
        self.format = QComboBox()
        for title, kind in [("Word document","docx"),("Excel tables","xlsx"),("PowerPoint slides","pptx"),("PNG images","png"),("JPEG images","jpg"),
                            ("Web page (HTML)","html"),("Plain text","txt"),("Markdown text","md"),("Pictures inside the PDF","pictures"),("Separate PDFs","pdf")]:
            self.format.addItem(title,kind)
        self.format.setCurrentIndex(self.format.findData(preset or ("pdf" if split else "docx")))
        self.range = QLineEdit("1-"+str(self.count) if self.count>1 else "1")
        self.group = QSpinBox()
        self.group.setRange(1,self.count)
        self.way = QComboBox()
        for title,key in (("Number of pages",None),("Bookmarks","bookmarks"),("File size","size")):
            self.way.addItem(title,key)
        self.marks = sum(level==1 for level,*_ in parent.doc.pdf.get_toc())
        self.limit = QDoubleSpinBox()
        self.limit.setRange(.1,2000)
        self.limit.setDecimals(1)
        self.limit.setValue(10)
        self.limit.setSuffix(" MB")
        self.way_label = label("Split by",14,INK,600)
        self.limit_label = label("Largest file",14,INK,600)
        self.dpi = QComboBox()
        for dpi in (72,96,150,200,300):
            self.dpi.addItem(f"{dpi} dpi",dpi)
        self.dpi.setCurrentIndex(2)
        self.table_strategy = QComboBox()
        self.table_strategy.addItem("Table borders","lines")
        self.table_strategy.addItem("Text alignment","text")
        self.table_label = label("Detect tables",14,INK,600)
        self.group_label = label("Pages per PDF",14,INK,600)
        self.dpi_label = label("Resolution",14,INK,600)
        for title, field in [(label("Save as",14,INK,600),self.format),
                             (label(f"Pages (1–{self.count})" if self.count>1 else "Page",14,INK,600),self.range),
                             (self.way_label,self.way),(self.group_label,self.group),(self.limit_label,self.limit),(self.dpi_label,self.dpi),
                             (self.table_label,self.table_strategy)]:
            row = hbox(gap=10)
            title.setFixedWidth(137)
            field.setAccessibleName(title.text())
            field.setMinimumHeight(36)
            row.addWidget(title)
            row.addWidget(field,1)
            col.addLayout(row)
        self.note = label("",14,MUTED)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(65)
        col.addWidget(self.note)
        col.addWidget(rule())
        row = hbox(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel",None,self.reject))
        self.ok = button("Choose folder…","FolderOpen",self.accept,style="primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        col.addLayout(row)
        self.format.currentIndexChanged.connect(self.update_summary)
        self.range.textChanged.connect(self.update_summary)
        self.group.valueChanged.connect(self.update_summary)
        self.way.currentIndexChanged.connect(self.update_summary)
        self.limit.valueChanged.connect(self.update_summary)
        self.update_summary()

    def update_summary(self):
        self.kind = self.format.currentData()
        for item in (self.table_label,self.table_strategy):
            item.setVisible(self.kind=="xlsx")
        way = self.way.currentData() if self.kind=="pdf" else None
        self.split = round(self.limit.value()*1000000) if way=="size" else way
        for item in (self.way_label,self.way):
            item.setVisible(self.kind=="pdf")
        for item in (self.group_label,self.group):
            item.setVisible(self.kind=="pdf" and not way)
        for item in (self.limit_label,self.limit):
            item.setVisible(way=="size")
        for item in (self.dpi_label,self.dpi):
            item.setVisible(self.kind in ("png","jpg"))
        try:
            self.pages = page_range(self.range.text(),self.count)
        except ValueError as exc:
            self.note.setText(str(exc))
            self.ok.setEnabled(False)
            return
        self.ok.setEnabled(True)
        step = self.group.value() if self.kind=="pdf" else 1
        n = (len(self.pages)+step-1)//step if self.kind in ("pdf","png","jpg") else 1
        text = f"Creates {n} {self.kind.upper()} file{'s' if n!=1 else ''} in a new folder."
        if way=="size":
            text = f"Creates as few PDFs as possible of up to {self.limit.value():g} MB each. A single page that is larger gets its own file."
        if way=="bookmarks":
            text = f"Creates a PDF for each of the {self.marks} main bookmarks, named after it. A page where one part ends and the next begins is put in both."
            if not self.marks:
                self.ok.setEnabled(False)
                self.note.setText("This PDF has no bookmarks. Make them with Document > Bookmarks > Find headings.")
                return
        if self.kind=="pictures":
            text = "Saves each picture used on these pages as its own file."
        if self.kind=="docx":
            text += " Keeps text styles, tables and pictures. Complex layouts can shift, so check the result."
        if self.kind=="pptx":
            text += " Each page becomes one slide picture. The text on it can’t be edited. Needs Microsoft PowerPoint."
        if self.kind=="xlsx":
            text += " One sheet per detected table. Cells contain editable text. Review the results."
        if self.kind in ("txt","md"):
            text += " Only selectable text is included."
        if self.protected:
            text += (" Each PDF keeps your password." if self.kind=="pdf"
                     else " These files will have no password protection.")
        else:
            text += " Enter ranges like 1, 3-5 to select pages."
        self.note.setText(text)
