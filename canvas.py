"""The page view: continuous scrolling, selection, drawing and typing directly on pages."""
from bisect import bisect_left
from collections import Counter, OrderedDict
from math import ceil, floor, sqrt
import re
import time

from PySide6.QtCore import QSignalBlocker, Qt, QSize, QRectF, QPointF, QRect, QPoint, QEvent
from PySide6.QtGui import (QPainter, QColor, QPen, QPixmap, QImage, QFont, QFontMetricsF, QKeySequence,
                           QTextCursor, QTextBlockFormat, QTextCharFormat, QTextFormat)
from PySide6.QtWidgets import QWidget, QStyledItemDelegate, QStyle, QTextEdit, QMenu
import pymupdf as pdf

import joined
import lettering
import objects
import paragraphs
import pictures
import screenfont
import theme
from widgets import LEFT, BLUE, MUTED, CENTER, icon, rgb
from document import FONTS, replace_span, segments

TOOLS = {
    "Hand": ("MousePointer2", "Double-click text to change it. Drag over text to copy it. Click an item to move it."),
    "Edit": ("TextCursorInput", "Click any text and type. Click a picture to read its words or replace it. Drag text to move it."),
    "Text": ("Type", "Click where you want to type."),
    "Highlight": ("Highlighter", "Drag across words to highlight them."),
    "Underline": ("Underline", "Drag across words to underline them."),
    "Strike": ("Strikethrough", "Drag across words to strike them out."),
    "Draw": ("Pencil", "Drag to draw freehand."),
    "Line": ("Minus", "Drag to draw a line. Hold Shift to keep it straight."),
    "Arrow": ("MoveUpRight", "Drag toward the thing you want to point at."),
    "Box": ("Square", "Drag to draw a rectangle."),
    "Oval": ("Circle", "Drag to draw an oval."),
    "Tick": ("Check", "Click a box to tick it. Click a tick to remove it."),
    "Link": ("Link", "Drag over the words or picture to link. Click an existing link to change it."),
    "Whiteout": ("Eraser", "Covers content visually. Underlying text remains readable. Use Redact to remove it."),
    "Image": ("ImagePlus", "Click to place the image, or drag to set its size."),
    "Sign": ("Signature", "Click to place your signature, or drag to set its size."),
    "Stamp": ("Stamp", "Click to place the stamp, or drag to set its size."),
    "Note": ("StickyNote", "Click to add a comment, or click an existing note to edit it."),
    "Crop": ("Crop", "Drag around the part of the page you want to keep."),
    "Redact": ("ScanLine", "Drag over content to remove it permanently."),
    "Snapshot": ("Camera", "Drag to copy part of the page. Hold Shift and drag to save a PNG picture."),
    "Edit field": ("Settings2", "Click a form field to move or change it."),
    "Text field": ("TextSelect", "Drag where the text field should go."),
    "Checkbox": ("SquareCheckBig", "Drag where the checkbox should go."),
    "Drop-down": ("Rows3", "Drag where the drop-down should go."),
}
LABELS = {"Hand": "Select", "Edit": "Edit text", "Text": "Add text", "Draw": "Pen", "Whiteout": "White out"}
MARKUP = ("Highlight", "Underline", "Strike")
PLACED = ("Image", "Sign", "Stamp")
ONCE = ("Line", "Arrow", "Box", "Oval") + PLACED
QT_FONTS = {"Helvetica": "Arial", "Times": "Times New Roman", "Courier": "Courier New", "Original": "Segoe UI"}
MARGIN, GAP = 26, 18
CACHE_PIXELS = 60_000_000
WHOLE = 12_000_000      # Larger pages are drawn in tiles, only where they can be seen.
TILE, TILES = 768, 90
STYLE = QTextFormat.Property.UserProperty.value+1


def render(page, scale):
    bounds = page.rect
    if not 0 < bounds.width < 100000 or not 0 < bounds.height < 100000:
        raise ValueError("Unsupported page size.")
    scale = min(scale, sqrt(18000000/bounds.get_area()), 12000/max(bounds.width, bounds.height))
    pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False, colorspace=pdf.csRGB)
    image = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(image)


def shot(source, scale, clip=None):
    """Draw a display list at an exact scale. Returns (pixmap, left, top) in pixels."""
    pix = source.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=0, colorspace=pdf.csRGB, clip=clip)
    image = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(image), pix.x, pix.y


def qrect(box):
    return QRectF(box.x0, box.y0, box.width, box.height)


def page_sizes(doc):
    """Read each displayed rectangle once, including rotation and cropping."""
    return [(rect.width,rect.height) for rect in (page.rect for page in doc)]


class Thumbnails(QStyledItemDelegate):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.cache = OrderedDict()

    def sizeHint(self, option, index):
        return QSize(145, 162)

    def paint(self, p, option, index):
        i = index.row()
        if not self.window.doc or i >= len(self.window.doc.pdf):
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = option.rect
        active = option.state & QStyle.StateFlag.State_Selected
        if active or option.state & QStyle.StateFlag.State_MouseOver:
            p.setBrush(QColor(theme.color("#fdecec" if active else "#f3f3f3")))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(rect.adjusted(9, 2, -9, -2), 9, 9)
        accent = QColor(theme.color(BLUE))
        try:
            if i not in self.cache:
                page = self.window.doc.pdf[i]
                self.cache[i] = render(page, min(208/page.rect.width, 232/page.rect.height))
                if len(self.cache) > 64:
                    self.cache.popitem(last=False)
            thumb = self.cache[i]
            size = thumb.size()/2
            box = QRect(0, 0, max(1, size.width()), max(1, size.height()))
            box.moveCenter(rect.center()-QPoint(0, 11))
            p.drawPixmap(box, thumb)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(accent if active else QColor(theme.color("#d0d0d0")), 2 if active else 1))
            p.drawRoundedRect(box.adjusted(-1, -1, 1, 1), 2, 2)
        except Exception:
            p.setPen(QColor(theme.color(MUTED)))
            p.drawText(rect, CENTER, "No preview")
        p.setPen(accent if active else QColor(theme.color(MUTED)))
        font = p.font()
        font.setBold(bool(active))
        font.setPixelSize(12)
        p.setFont(font)
        p.drawText(rect.adjusted(0, 133, 0, -5), CENTER, str(i+1))
        p.restore()


STYLE_KEYS = {Qt.Key.Key_B:"bold",Qt.Key.Key_I:"italic",Qt.Key.Key_U:"underline"}


class InlineText(QTextEdit):
    """Typing area placed on the page. The canvas decides what happens to the text."""
    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setAcceptRichText(False)
        self.setFrameShape(QTextEdit.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        self.past, self.future, self.shown, self.typing = [], [], None, False
        self.textChanged.connect(self.changed)

    # The look of the letters is corrected while typing, which Qt would count as steps.
    # So the page keeps its own list of what was typed.

    def begin(self):
        self.document().setUndoRedoEnabled(False)
        self.shown = self.snapshot()

    def snapshot(self):
        return self.toPlainText(), self.canvas.runs(), self.textCursor().position(), time.monotonic()

    def changed(self):
        self.canvas.fit_editor()
        if self.shown is None:
            return
        old, new = self.shown, self.snapshot()
        if new[0] == old[0]:
            return
        # Letters typed one after another in a word are one step.
        added = new[2] == old[2]+1 and len(new[0]) == len(old[0])+1 and new[0][old[2]:new[2]].isalnum()
        if not (added and self.past and self.typing and new[3]-old[3] < 2):
            self.past.append(old)
        self.typing = added
        self.shown, self.future = new, []

    def travel(self, back):
        source, target = (self.past, self.future) if back else (self.future, self.past)
        if source:
            target.append(self.shown)
            left, self.shown, self.typing = self.shown[0], source.pop(), False
            text, runs = self.shown[:2]
            # The cursor goes to the place that changed.
            same = 0
            while same < min(len(left), len(text)) and left[-1-same] == text[-1-same]:
                same += 1
            self.shown = text, runs, len(text)-same, 0
            self.canvas.restore(*self.shown[:3])

    def undo(self):
        super().undo() if self.shown is None else self.travel(True)

    def redo(self):
        super().redo() if self.shown is None else self.travel(False)

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        if self.shown is not None and len(menu.actions()) > 1:
            for action, steps, run in zip(menu.actions(), (self.past, self.future), (self.undo, self.redo)):
                action.setEnabled(bool(steps))
                action.triggered.connect(run)
        menu.exec(e.globalPos())
        menu.deleteLater()

    def keyPressEvent(self, e):
        if self.shown is not None and (e.matches(QKeySequence.StandardKey.Undo) or e.matches(QKeySequence.StandardKey.Redo)):
            self.travel(e.matches(QKeySequence.StandardKey.Undo))
            return
        if e.modifiers()==Qt.KeyboardModifier.ControlModifier and e.key() in STYLE_KEYS:
            self.canvas.format_selection(STYLE_KEYS[e.key()])
            return
        key, field = e.key(), self.canvas.editing["mode"] == "field"
        single = field and not self.canvas.editing["multiline"]
        enter = key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if key == Qt.Key.Key_Escape or (enter and (single or e.modifiers() & Qt.KeyboardModifier.ControlModifier)):
            if not self.canvas.finish_text():
                return
            if key == Qt.Key.Key_Escape and self.canvas.tool == "Text":
                self.canvas.window.select("Hand")
            self.canvas.setFocus()
        elif field and key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.canvas.next_field(-1 if key == Qt.Key.Key_Backtab else 1)
        else:
            super().keyPressEvent(e)

    def event(self, e):
        if e.type()==QEvent.Type.ShortcutOverride and e.modifiers()==Qt.KeyboardModifier.ControlModifier and e.key() in STYLE_KEYS:
            e.accept()
            return True
        # Tab moves between form fields instead of leaving the page.
        if e.type() == QEvent.Type.ShortcutOverride and (e.matches(QKeySequence.StandardKey.Undo) or e.matches(QKeySequence.StandardKey.Redo)):
            e.accept()
        return super().event(e)


class Canvas(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.tool = "Hand"
        self.scale = 1
        self.sizes, self.boxes, self.stale = [], [], True
        self.cache = OrderedDict()
        self.tiles, self.lists = OrderedDict(), OrderedDict()
        self.info = {}
        self.selected = None        # (page, xref)
        self.words = None           # (page, first word, last word)
        self.action = None
        self.strokes = []
        self.over = None
        self.review_word = None
        self.said = None        # The word being read aloud: (page, box).
        self.across = 1         # Pages side by side.
        self.cover = False
        self.mouse = None
        self.editing = None
        self.editor = None
        self.under = None           # (page, that page without the text being typed, its file)
        self.overlay = QPixmap()
        self.small = False
        self.data, self.wide = None, None
        self.stamp = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Document pages")

    # Layout and rendering

    @property
    def pix(self):
        """The rendered image of the active page."""
        doc = self.window.doc
        return self.image(doc.index) if doc else QPixmap()

    def invalidate(self, index=None):
        """Forget rendered and extracted content after an edit. None means every page."""
        if index is None:
            self.cache.clear()
            self.tiles.clear()
            self.lists.clear()
            self.info.clear()
            # Keep the current layout usable for the mouse until refresh() replaces it.
            self.stale = True
        else:
            self.lists.pop(index, None)
            for store in (self.cache, self.tiles):
                for key in [k for k in store if k[0] == index]:
                    del store[key]
            self.info.pop(index, None)
        self.update()

    def clear(self):
        self.cancel_text()
        self.invalidate()
        self.selected = self.words = self.action = self.over = None
        self.strokes, self.boxes = [], []

    def refresh(self, scale, across=1, cover=False):
        """Place the pages: one under the other, or side by side in rows of two."""
        doc = self.window.doc.pdf
        if self.stale or len(self.sizes) != len(doc):
            self.stale = False
            self.sizes = page_sizes(doc)
        self.across = across = max(1, min(across, len(self.sizes)))
        self.cover = cover and across == 2
        # Reserve the empty left column without creating a selectable blank page.
        rows = [self.sizes[:1]] if self.cover else []
        rows.extend(self.sizes[i:i+across] for i in range(int(self.cover), len(self.sizes), across))
        # A widget can't be taller than about 16 million pixels.
        total = sum(max(h for _, h in row) for row in rows)
        scale = min(scale, 15_000_000/total)
        self.scale = scale
        column = max(w for w, _ in self.sizes)*scale
        wide = column*across + GAP*(across-1)
        top, self.boxes, self.row_bounds = MARGIN, [], []
        for row in rows:
            tall = max(h for _, h in row)*scale
            for n, (w, h) in enumerate(row, start=int(self.cover and not self.boxes)):
                left = MARGIN + n*(column+GAP) + (column-w*scale)/2
                self.boxes.append(QRectF(left, top + ((tall-h*scale)/2 if across > 1 else 0), w*scale, h*scale))
            self.row_bounds.append((top+tall,top,len(self.boxes)-len(row),len(self.boxes)))
            top += tall + GAP
        self.setFixedSize(round(wide+2*MARGIN), round(top-GAP+MARGIN))
        self.fit_editor()
        self.update()

    def wanted(self, index):
        """Pixels per point for the picture of a whole page, and whether tiles must add detail."""
        w, h = self.sizes[index]
        want = self.scale*self.devicePixelRatioF()
        if w*h*want*want <= WHOLE:
            return want, False
        return sqrt(WHOLE/4/(w*h)), True

    def slot(self, index):
        """Cache key for a page. While its text is being typed, the page is drawn without that text."""
        return index, bool(self.under and self.under[0] == index)

    def source(self, index):
        """The page prepared for drawing, so zooming doesn't read it again."""
        if self.under and self.under[0] == index:
            return self.under[1]
        if index not in self.lists:
            page = self.window.doc.pdf[index]
            if not 0 < page.rect.width < 100000 or not 0 < page.rect.height < 100000:
                raise ValueError("Unsupported page size.")
            self.lists[index] = page.get_displaylist()
            while len(self.lists) > 12:
                self.lists.popitem(last=False)
        self.lists.move_to_end(index)
        return self.lists[index]

    def paint_page(self, p, index, seen, start):
        """Draw a page pixel for pixel. Returns True when more has to be drawn later."""
        box, ratio = self.boxes[index], self.devicePixelRatioF()
        want, tiled = self.wanted(index)
        slot = self.slot(index)
        entry = self.cache.get(slot)
        late = lambda: time.perf_counter()-start > .045
        # Heavy pages render one at a time so scrolling stays responsive.
        if not (entry and entry[0] == want) and late():
            if entry:
                p.drawPixmap(box, entry[1], QRectF(entry[1].rect()))
            else:
                p.fillRect(box, QColor("white"))
            return True
        image = self.image(index)
        # Start on a whole screen pixel. Anything in between would blur the letters.
        screen = p.deviceTransform()
        corner = screen.map(box.topLeft())
        corner = QPointF(round(corner.x()), round(corner.y()))
        back = screen.inverted()[0]
        if not tiled:
            image.setDevicePixelRatio(ratio)
            p.drawPixmap(back.map(corner), image)
            return False
        want = self.scale*ratio
        w, h = (ceil(v*want) for v in self.sizes[index])
        x0, y0 = (seen.left()-box.left())*ratio, (seen.top()-box.top())*ratio
        x1, y1 = (seen.right()-box.left())*ratio, (seen.bottom()-box.top())*ratio
        spots = [(x, y) for y in range(max(0, int(y0-2)//TILE), min(h-1, int(y1+2))//TILE+1) for x in range(max(0, int(x0-2)//TILE), min(w-1, int(x1+2))//TILE+1)]
        missing = [s for s in spots if (*slot, want, *s) not in self.tiles]
        waiting = False
        if missing:
            p.drawPixmap(box, image, QRectF(image.rect()))
        for x, y in spots:
            key = *slot, want, x, y
            if key not in self.tiles:
                if late() and waiting is None:
                    continue
                clip = pdf.Rect(x*TILE/want, y*TILE/want, min(w, (x+1)*TILE)/want, min(h, (y+1)*TILE)/want)
                self.tiles[key] = shot(self.source(index), want, clip)
                if late():
                    waiting = None      # Show this one now and the rest in the next round.
            self.tiles.move_to_end(key)
            tile, left, top = self.tiles[key]
            tile.setDevicePixelRatio(ratio)
            p.drawPixmap(back.map(corner+QPointF(left, top)), tile)
        while len(self.tiles) > max(TILES, len(spots)):
            self.tiles.popitem(last=False)
        return any((*slot, want, *s) not in self.tiles for s in spots)

    def image(self, index):
        want = self.wanted(index)[0]
        slot = self.slot(index)
        entry = self.cache.get(slot)
        if not entry or entry[0] != want:
            entry = want, shot(self.source(index), want)[0]
            self.cache[slot] = entry
        self.cache.move_to_end(slot)
        while len(self.cache) > 2 and sum(p.width()*p.height() for _, p in self.cache.values()) > CACHE_PIXELS:
            self.cache.popitem(last=False)
        return entry[1]

    def visible(self, area):
        if not self.boxes:
            return []
        low, high = area.top()-4, area.bottom()+4
        visible = []
        # Rows are sorted even when facing pages have very different heights.
        index = bisect_left(self.row_bounds,(low,))
        while index < len(self.row_bounds):
            _,top,start,end = self.row_bounds[index]
            if top > high:
                break
            for i in range(start,end):
                box = self.boxes[i]
                if box.bottom() >= low and box.top() <= high:
                    visible.append(i)
            index += 1
        return visible

    def details(self, index):
        """Extracted items used for hit testing, loaded once per page."""
        if index not in self.info:
            page = self.window.doc.pdf[index]
            turn = page.rotation_matrix
            order = sorted(page.get_text("words"), key=lambda w: w[5:8])
            fields = [(f.xref, (f.rect*turn).normalize(), f.field_type, f.field_flags) for f in page.widgets()]
            self.info[index] = {
                "items": objects.listing(self.window.doc.pdf, page),
                "words": [((pdf.Rect(w[:4])*turn).normalize(), joined.clean(w[4].replace("\xa0", " ")), w[5:7]) for w in order],
                "links": [(pdf.Rect(link["from"]), link) for link in page.get_links()],
                "fields": fields, "spans": None}
        return self.info[index]

    def tick_box(self, index, point):
        """The printed box under the pointer, or a mark of the usual size."""
        info = self.details(index)
        if "ticks" not in info:
            info["ticks"] = objects.printed_boxes(self.window.doc.pdf[index])
        spot = pdf.Point(point.x(), point.y())
        near = [b for b in info["ticks"] if (b+(-3, -3, 3, 3)).contains(spot)]
        if near:
            box = min(near, key=lambda b: b.get_area())
            side = min(box.width, box.height)*.92
            spot = (box.tl+box.br)/2
        else:
            side = self.window.tick["size"]
        return pdf.Rect(spot.x-side/2, spot.y-side/2, spot.x+side/2, spot.y+side/2)

    def pictures(self, index):
        info = self.details(index)
        if "pictures" not in info:
            page = self.window.doc.pdf[index]
            info["pictures"] = [p["box"] for p in pictures.listing(page) if p["box"].get_area() < page.rect.get_area()*.85]
        return info["pictures"]

    def spans(self, index):
        info = self.details(index)
        if info["spans"] is None:
            page = self.window.doc.pdf[index]
            # Text turned sideways on the screen is still edited one piece at a time.
            info["spans"] = paragraphs.items(page, self.window.whole) + [s for s in segments(page) if s["angle"] != page.rotation]
        return info["spans"]

    # Coordinates

    def page_at(self, pos):
        """The page under a widget position, or the nearest one."""
        def distance(i):
            box = self.boxes[i]
            return (max(box.top()-pos.y(), pos.y()-box.bottom(), 0), max(box.left()-pos.x(), pos.x()-box.right(), 0))
        return min(range(len(self.boxes)), key=distance)

    def same_row(self, one, other):
        across = getattr(self, "across", 1)
        return (one + self.cover) // across == (other + self.cover) // across

    def to_page(self, index, pos, clamp=True):
        box = self.boxes[index]
        x, y = (pos.x()-box.x())/self.scale, (pos.y()-box.y())/self.scale
        if clamp:
            w, h = self.sizes[index]
            x, y = min(max(0., x), w), min(max(0., y), h)
        return QPointF(x, y)

    def to_widget(self, index, x, y):
        box = self.boxes[index]
        return QPointF(box.x()+x*self.scale, box.y()+y*self.scale)

    def area_of(self, index, box):
        return QRectF(self.to_widget(index, box.x0, box.y0), self.to_widget(index, box.x1, box.y1))

    def reveal(self, index, box):
        area = self.area_of(index, box)
        self.window.area.ensureVisible(round(area.center().x()), round(area.center().y()),
                                       round(min(area.width()/2+60, 260)), round(min(area.height()/2+60, 200)))

    # Hit testing

    def item_at(self, index, point):
        slack = 3/self.scale
        for item in self.details(index)["items"]:
            if (item[1] + (-slack, -slack, slack, slack)).contains(pdf.Point(point.x(), point.y())):
                return item
        return None

    def selected_item(self):
        if self.selected and self.window.doc and self.selected[0] < len(self.window.doc.pdf):
            for item in self.details(self.selected[0])["items"]:
                if item[0] == self.selected[1]:
                    return item
        self.selected = None
        return None

    def handles(self, index, box):
        area = self.area_of(index, box)
        x, y = (area.left(), area.center().x(), area.right()), (area.top(), area.center().y(), area.bottom())
        return {(i, j): QPointF(x[i], y[j]) for i in range(3) for j in range(3) if (i, j) != (1, 1)}

    def handle_at(self, pos):
        item = self.selected_item()
        if not item or not item[2]:
            return None
        found = [(abs(point.x()-pos.x())+abs(point.y()-pos.y()), key)
                 for key, point in self.handles(self.selected[0], item[1]).items()
                 if abs(point.x()-pos.x()) <= 8 and abs(point.y()-pos.y()) <= 8]
        return min(found)[1] if found else None

    def word_at(self, index, point, reach=0):
        """The word under a point, or the nearest one within reach page points."""
        best = None
        for i, (box, _, _) in enumerate(self.details(index)["words"]):
            dx = max(box.x0-point.x(), point.x()-box.x1, 0)
            dy = max(box.y0-point.y(), point.y()-box.y1, 0)
            # Staying on the same line matters more than horizontal distance.
            distance = dx + dy*4
            if (dx <= reach and dy <= reach) and (best is None or distance < best[0]):
                best = distance, i
        return None if best is None else best[1]

    def find_span(self, index, point):
        spot = pdf.Point(point.x(), point.y())
        hits = [s for s in self.spans(index) if s["display"].contains(spot)]
        if hits and hits[0].get("scan"):
            return min(hits, key=lambda s: s["display"].get_area())
        return hits[0] if hits else None

    def field_at(self, index, point):
        return next((f for f in self.details(index)["fields"] if f[1].contains(pdf.Point(point.x(), point.y()))), None)

    def link_at(self, index, point):
        return next((link for box, link in self.details(index)["links"]
                     if box.contains(pdf.Point(point.x(), point.y()))), None)

    # Selection

    def reset(self):
        """Drop any gesture in progress, for example after changing tools."""
        self.strokes = []
        self.action = self.over = None
        self.setCursor({"Hand": Qt.CursorShape.ArrowCursor, "Edit": Qt.CursorShape.ArrowCursor,
                        "Text": Qt.CursorShape.IBeamCursor}.get(self.tool, Qt.CursorShape.CrossCursor))
        self.update()

    def choose(self, index=None, xref=None):
        self.selected = (index, xref) if xref else None
        self.words = None
        self.window.show_options()
        self.update()

    def picked_words(self):
        if not self.words or not self.window.doc:
            return []
        index, a, b = self.words
        return self.details(index)["words"][min(a, b):max(a, b)+1]

    def picked_text(self):
        text, line = "", None
        for _, word, place in self.picked_words():
            text += ("" if line is None else " " if place == line else "\n") + word
            line = place
        return text

    def picked_lines(self, words=None):
        """One box per line of selected words, so a highlight has no gaps."""
        lines = OrderedDict()
        for box, _, place in words or self.picked_words():
            lines[place] = lines[place] | box if place in lines else pdf.Rect(box)
        return list(lines.values())

    def select_all(self):
        index = self.window.doc.index
        count = len(self.details(index)["words"])
        self.selected = None
        self.words = (index, 0, count-1) if count else None
        self.window.show_options()
        self.update()

    # Typing on the page

    def begin_text(self, mode, index, box, meta, text="", **extra):
        """Open the typing area. Modes: new, item, span and field."""
        self.finish_text()
        self.selected = self.words = None
        self.editing = dict(mode=mode, index=index, box=pdf.Rect(box), meta=dict(meta), text=text,
                            multiline=True, **{k: v for k, v in extra.items() if k != "multiline"})
        self.editing["multiline"] = extra.get("multiline", True)
        state = self.editing
        for key in ("ready", "dressed", "arranged", "paper", "top_margin", "left_margin", "first"):
            state.pop(key, None)
        state["faces"], state["worn"], state["styles"] = {}, {None: None}, [None]
        self.editor = InlineText(self)
        self.editor.setPlainText(text)
        if state.get("print"):
            # Words of a picture: one style for each word and one for each gap.
            state["styles"] = state["print"]["styles"]
            self.mark([(m.start(), len(m[0]), n) for n, m in enumerate(re.finditer(r"\S+|\s+", text)) if n < len(state["styles"])])
        elif mode == "para" and not state.get("scan"):
            # Every word keeps its own look, such as one bold word in a line.
            chars, known, runs = paragraphs.styled(state["item"], text, {}), {}, []
            state["styles"] = []
            for n, (_, style) in enumerate(chars):
                if id(style) not in known:
                    known[id(style)] = len(state["styles"])
                    state["styles"].append(style)
                if runs and runs[-1][1] == known[id(style)]:
                    continue
                runs.append((n, known[id(style)]))
            state["styles"] = state["styles"] or [state["item"]["chars"][0]["style"]]
            self.mark([(start, end-start, which) for (start, which), end in zip(runs, [n for n, _ in runs[1:]]+[len(text)])])
        elif mode == "span":
            state["styles"] = [{k: state["span"][k] for k in ("font", "size", "flags", "color")}]
        if state.get("reopen"):
            state["styles"],runs = state.pop("reopen")
            self.mark(runs)
        elif mode=="item" and meta.get("rich"):
            offsets = [0]
            for c in text:
                offsets.append(offsets[-1]+1+(ord(c)>65535))
            for start,length,style in meta["rich"]:
                if 0<=start<start+length<=len(text):
                    state["styles"].append({"local":style})
                    self.mark([(offsets[start],offsets[start+length]-offsets[start],len(state["styles"])-1)])
        self.hide_original()
        state["ready"] = True
        self.style_editor()
        self.editor.show()
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.select(QTextCursor.SelectionType.Document) if mode == "field" else cursor.setPosition(min(extra["caret"], len(text))) if "caret" in extra else cursor.movePosition(QTextCursor.MoveOperation.End)
        self.editor.setTextCursor(cursor)
        if mode != "field":
            self.editor.begin()
        elif extra.get("most"):
            self.editor.textChanged.connect(self.keep_short)
        self.window.show_options()
        self.window.hint()
        self.update()

    def keep_short(self):
        """A field with room for a fixed number of letters takes no more than that."""
        text, most = self.editor.toPlainText(), self.editing["most"]
        if len(text) > most:
            at = min(self.editor.textCursor().position(), most)
            self.editor.setPlainText(text[:most])
            cursor = self.editor.textCursor()
            cursor.setPosition(at)
            self.editor.setTextCursor(cursor)
            self.window.notice(f"This field has room for {most} letters.")

    def hide_original(self):
        """Prepare the page without the text being typed, so the words are changed on the page itself."""
        state, doc = self.editing, self.window.doc.pdf
        index, mode = state["index"], state["mode"]
        self.under = None
        try:
            if mode == "item":
                kind, value = doc.xref_get_key(state["xref"], "F")
                before = int(value) if kind == "int" else 0
                try:
                    doc.xref_set_key(state["xref"], "F", str(before | 2))
                    objects.refresh(doc)
                    self.under = index, doc[index].get_displaylist(), None
                finally:
                    doc.xref_set_key(state["xref"], "F", str(before))
                    objects.refresh(doc)
            elif mode in ("para", "span") and not state.get("scan"):
                copy = pdf.open()
                copy.insert_pdf(doc, from_page=index, to_page=index, links=False)
                page = copy[0]
                if mode == "para":
                    paragraphs.remove(page, state["item"]["chars"])
                else:
                    replace_span(page, state["span"])
                self.under = index, page.get_displaylist(), copy
        except Exception:
            self.under = None       # The typing area then covers the words with the color of the paper.

    def paper(self):
        """The color behind the text, for places where the words can't be hidden."""
        state = self.editing
        try:
            image = self.image(state["index"])
            ratio = image.width()/self.sizes[state["index"]][0]
            box = state["box"]
            part = image.copy(QRect(round(box.x0*ratio), round(box.y0*ratio), max(1, round(box.width*ratio)), max(1, round(box.height*ratio)))).toImage()
            part = part.scaled(min(60, part.width()), min(30, part.height()), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
            return Counter(part.pixelColor(x, y).name() for x in range(part.width()) for y in range(part.height())).most_common(1)[0][0]
        except Exception:
            return "#ffffff"

    def style_editor(self):
        if not self.editor:
            return
        state = self.editing
        mode, meta = state["mode"], state["meta"]
        ink = objects.hexcolor(meta["color"])
        frame = "none"
        if mode == "field":
            paper, frame = "#ffffff", "1px solid #c62828"
        elif self.under or mode == "new" or state.get("print"):
            paper = "transparent"
        else:
            if "paper" not in state:
                state["paper"] = self.paper()
            paper = state["paper"]
        if mode == "field" and ink > "#e0e0e0":
            paper = "#5f5f5f"      # White text needs a darker background while typing.
        self.editor.setStyleSheet(f"QTextEdit{{background:{paper};color:{ink};border:{frame};padding:0;border-radius:0}}")
        self.fit_editor()

    def screen_font(self, style, letters):
        """(family, size in points, bold, italic, color, width of the measured letters on the page, those letters) that shows a style as the page does."""
        state, meta = self.editing, self.editing["meta"]
        page, look, code, family = None, state.get("look"), None, None
        size, color = meta["size"], objects.hexcolor(meta["color"])
        if style and "local" in style and state["mode"] in ("new","item"):
            meta = {**meta,**style["local"]}
            style = None
        if style and "print" in style and not style["font"]:
            family, latin = lettering.JOINED[lettering.plain(style["name"])]
            shown = [family, {"segoeui": "Segoe UI", "timesnewroman": "Times New Roman"}[latin]]
            return shown, style["size"], style["bold"], False, f"#{style['color']:06x}", style["wide"] if style["print"] == " " else 0, style["print"]
        if style and "print" in style:
            return screenfont.family(style["font"]) or "Arial", style["size"], False, False, f"#{style['color']:06x}", style["wide"], style["print"]
        sample, natural = "".join(sorted(letters)), 0
        shaped = any("\u0590" <= c <= "\u109f" for c in letters)
        if style:
            style = paragraphs.restyle(style, paragraphs.changes(meta, state["before"]))
            size, color = style["size"], f"#{style['color']:06x}"
            doc, usual = self.window.doc.pdf, set(state["text"])
            page = doc[state["index"]]
            try:
                if shaped:
                    face, _ = paragraphs.latin_face(doc, page, style, "".join(letters), usual, state["faces"])
                else:
                    # Windows shows the letters that this font lacks in another one.
                    good, _ = paragraphs.split(doc, page, style, letters, usual, state["faces"])
                    face, sample = paragraphs.choose_face(doc, page, style, good | {" "}, state["faces"]), "".join(sorted(good))
                family = face and screenfont.family(face.font, face.code)
                natural = face.length(sample, size) if face and not shaped else 0
            except ValueError:
                pass
            bold, italic = style["bold"], style["italic"]
        else:
            bold, italic = meta["bold"], meta["italic"]
            if not state.get("scan") and meta["family"] in FONTS:
                code = FONTS[meta["family"]][int(bold)+2*int(italic)]
                family = None if shaped else screenfont.family(code=code)
                natural = pdf.get_text_length(sample, code, size)
        if family:
            return family, size, False, False, color, natural, sample
        plain = look or "Arial" if meta["family"] == "Original" else QT_FONTS.get(meta["family"], meta["family"])
        return plain, size, bold, italic, color, 0, ""

    def format_selection(self, key):
        state, editor = self.editing, self.editor
        if not editor or not editor.textCursor().hasSelection():
            self.window.notice("Select the letters to format first.")
            return
        if state["mode"] not in ("para","item","new") or state.get("scan") or (
                state["mode"]=="para" and paragraphs.SHAPED.search(editor.toPlainText())):
            self.window.notice("Selection formatting is unavailable for this text. Use an added text box.")
            return
        cursor = editor.textCursor()
        lo,hi = cursor.selectionStart(),cursor.selectionEnd()
        pieces = [(max(lo,a),min(hi,a+n),i) for a,n,i in self.runs() if max(lo,a)<min(hi,a+n)]
        if not pieces:
            return
        def active(i):
            style = state["styles"][i] or {}
            if state["mode"]=="para":
                base = paragraphs.restyle(style,paragraphs.changes(state["meta"],state["before"]))
            else:
                base = state["meta"]
            return style.get("local",{}).get(key,base.get(key,False))
        value = not all(active(i) for _,_,i in pieces)
        variants, marks = {}, []
        for start,end,i in pieces:
            if i not in variants:
                style = dict(state["styles"][i] or {})
                style["local"] = {**style.get("local",{}),key:value}
                variants[i] = len(state["styles"])
                state["styles"].append(style)
            marks.append((start,end-start,variants[i]))
        editor.past.append(editor.snapshot())
        with QSignalBlocker(editor):
            self.mark(marks)
        state["worn"] = {}
        self.fit_editor()
        editor.setTextCursor(cursor)
        editor.shown,editor.future,editor.typing = editor.snapshot(),[],False
        editor.setFocus()

    def selection_runs(self):
        # Qt positions count UTF-16 code units. PDF and HTML ranges count characters.
        offsets = [0]
        for n,c in enumerate(self.editor.toPlainText()):
            if ord(c)>65535:
                offsets.append(n)
            offsets.append(n+1)
        runs = []
        for a,length,i in self.runs():
            style = self.editing["styles"][i] or {}
            if style.get("local"):
                runs.append([offsets[a],offsets[a+length]-offsets[a],style["local"]])
        return runs

    def runs(self):
        """(start, length, style number) of the typed text."""
        parts, block = [], self.editor.document().begin()
        while block.isValid():
            walk = block.begin()
            while not walk.atEnd():
                piece = walk.fragment()
                parts.append((piece.position(), piece.length(), piece.charFormat().property(STYLE) or 0))
                walk += 1
            block = block.next()
        return parts

    def mark(self, runs):
        cursor = QTextCursor(self.editor.document())
        for start, length, which in runs:
            cursor.setPosition(start)
            cursor.setPosition(start+length, QTextCursor.MoveMode.KeepAnchor)
            look = QTextCharFormat()
            look.setProperty(STYLE, which)
            cursor.mergeCharFormat(look)

    def restore(self, text, runs, position):
        """Go back to text typed earlier."""
        with QSignalBlocker(self.editor):
            self.editor.setPlainText(text)
            self.mark(runs)
        self.editing["worn"] = {None: None}
        self.editing.pop("arranged", None)
        self.fit_editor()
        cursor = self.editor.textCursor()
        cursor.setPosition(min(position, len(text)))
        self.editor.setTextCursor(cursor)

    def veil(self):
        """Words of a picture that didn't change stay visible as they are, so their typed copy is not drawn."""
        state, text = self.editing, self.editor.toPlainText()
        first, start = paragraphs.scan_changed(state["item"], text)
        if state.get("first", 0) != first:
            state["first"] = first
            self.update()
        with QSignalBlocker(self.editor):
            cursor = QTextCursor(self.editor.document())
            doubtful = state.get("unsure", ())
            for at, length, which in self.runs():
                color = QColor(f"#{state['styles'][which]['color']:06x}")
                for a, b, alpha in ((at, min(at+length, start), 0), (max(at, start), at+length, 255)):
                    if a < b:
                        look = QTextCharFormat()
                        color.setAlpha(alpha)
                        look.setForeground(color)
                        # A word that may have been read wrongly is marked under the picture, until it is typed again.
                        marked = not alpha and not which % 2 and which//2 in doubtful
                        look.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline if marked else QTextCharFormat.UnderlineStyle.NoUnderline)
                        look.setUnderlineColor(QColor("#d93025"))
                        cursor.setPosition(a)
                        cursor.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
                        cursor.mergeCharFormat(look)

    def settle(self):
        """A word typed in a gap between scanned words looks like the word before it."""
        text = self.editor.toPlainText()
        moved = [(at, length, which-1) for at, length, which in self.runs() if which % 2 and text[at:at+length].strip()]
        if moved:
            with QSignalBlocker(self.editor):
                self.mark(moved)
            self.editing["worn"] = {None: None}

    def dress(self):
        """Give the typed words the font, size and color they have on the page."""
        state, document = self.editing, self.editor.document()
        if state.get("print"):
            self.settle()
        parts, letters, text = self.runs(), {}, self.editor.toPlainText()
        for start, length, which in parts:
            letters.setdefault(which, set()).update(text[start:start+length])
        before = state.get("dressed", {})
        looks = {}
        for which in letters.keys() | {0}:
            key = self.scale, tuple(state["meta"].get(k) if k != "color" else tuple(state["meta"][k]) for k in ("family", "size", "bold", "italic", "color")), frozenset(letters.get(which, ()))
            old = before.get(which)
            looks[which] = old if old and old[0] == key else (key, self.screen_font(state["styles"][which], letters.get(which, set())))
        state["dressed"] = looks
        now = {which: (self.scale, look) for which, (_, look) in looks.items()}
        if all(state["worn"].get(which) == look for which, look in now.items()):
            return
        state["worn"].update(now)
        formats = {}
        for which, (_, (family, size, bold, italic, color, natural, sample)) in looks.items():
            font = QFont(family) if isinstance(family, str) else QFont(family[0])
            if not isinstance(family, str):
                font.setFamilies(family)
            font.setPointSizeF(max(.5, size*self.scale*72/self.logicalDpiY()))
            font.setBold(bold)
            font.setItalic(italic)
            font.setUnderline((state["styles"][which] or {}).get("local",{}).get("underline",False))
            font.setKerning(False)
            font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            font.setStyleStrategy(QFont.StyleStrategy.NoSubpixelAntialias)
            if natural:
                # Windows rounds letter sizes. Spread the difference so lines are as long as on the page.
                shown = QFontMetricsF(font, self).horizontalAdvance(sample)
                if abs(natural*self.scale/shown-1) < .06 or state.get("print"):
                    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, (natural*self.scale-shown)/len(sample))
            formats[which] = QTextCharFormat()
            formats[which].setFont(font)
            formats[which].setForeground(QColor(color))
            formats[which].setProperty(STYLE, which)
        with QSignalBlocker(self.editor):
            cursor = QTextCursor(document)
            document.setDefaultFont(formats[0].font())
            for start, length, which in parts:
                cursor.setPosition(start)
                cursor.setPosition(start+length, QTextCursor.MoveMode.KeepAnchor)
                cursor.mergeCharFormat(formats[which])
            if not parts:
                self.editor.setCurrentCharFormat(formats[0])
        self.editor.setCursorWidth(max(1, min(4, round(state["meta"]["size"]*self.scale/14))))

    def fit_editor(self):
        if not self.editor or not self.editing or not self.editing.get("ready") or self.editing["index"] >= len(self.boxes):
            return
        state = self.editing
        mode, meta, area, zoom = state["mode"], state["meta"], self.area_of(state["index"], state["box"]), self.scale
        if mode == "field":
            font = QFont(QT_FONTS.get(meta["family"], meta["family"]))
            font.setPixelSize(max(1, round(meta["size"]*zoom)))
            font.setBold(meta["bold"])
            font.setItalic(meta["italic"])
            self.editor.setFont(font)
            self.editor.document().setDefaultFont(font)
            self.editor.setGeometry(area.toRect())
            return
        self.dress()
        if state.get("print"):
            self.veil()
        document, size = self.editor.document(), meta["size"]
        page_width = self.sizes[state["index"]][0]
        # Where the first letters stand on the page, and how wide the lines may be.
        align, indent, pitch, wrap = "left", 0, size*1.25, False
        if mode == "para":
            item, ratio = state["item"], size/state["before"]["size"]
            line = item["lines"][0]
            align, wrap = item["align"], len(item["lines"]) > 1
            left, right = item["left"], item["display"].x1
            base = line["y"]+line["size"]*(ratio-1)*.8
            pitch, indent = (item["pitch"] or line["size"]*1.25)*ratio, item["indent"]
        elif mode == "span":
            left, right = state["box"].x0, state["box"].x1
            base = (pdf.Point(state["span"]["origin"])*self.window.doc.pdf[state["index"]].rotation_matrix).y
        else:
            left, right, wrap = state["box"].x0, state["box"].x1, bool(meta.get("wrap"))
            base = state["box"].y0+objects.baseline(meta)
        if align == "center":
            half = (left+right)/2
            room = 2*min(half-8, page_width-half-8)
        else:
            room = (right if align == "right" else page_width)-(8 if align == "right" else left+8)
        pad, head = 4, ceil(size*zoom*.45)
        wide = (paragraphs.line_width(state["item"])*ratio if mode == "para" else right-left+size*.06)*zoom if wrap else 0
        if not wrap:
            document.setTextWidth(-1)
            wide = document.idealWidth()-(state["left_margin"]+pad if "left_margin" in state else 0)+.5
            if wide > room*zoom > 40:
                # Long text continues on the next line at the edge of the page.
                wide, wrap = room*zoom, True
        self.editor.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth if wrap else QTextEdit.LineWrapMode.NoWrap)
        if align == "center":
            x = self.boxes[state["index"]].x()+(left+right)/2*zoom-wide/2
        elif align == "right":
            x = self.boxes[state["index"]].x()+right*zoom-wide
        else:
            x = self.boxes[state["index"]].x()+left*zoom
        x -= pad
        self.arrange(state, align, round(indent*zoom, 2), round(pitch*zoom, 2), pad+x-floor(x), None)
        document.setTextWidth(wide+2*pad+1)
        first = document.firstBlock()
        line = first.layout().lineAt(0)
        stands = document.documentLayout().blockBoundingRect(first).top()-state["top_margin"]
        stands += line.y()+line.ascent() if line.isValid() else size*zoom
        stands += .5/self.devicePixelRatioF()       # Letters are drawn on whole pixels.
        stand = self.boxes[state["index"]].y()+base*zoom
        if state.get("print"):
            # Letters are drawn on whole pixels, so take the nearest one and not always the upper one.
            stand = (round(stand*self.devicePixelRatioF())+.5)/self.devicePixelRatioF()
        # Qt rounds the frame margin to logical pixels. Feeding the fractional
        # remainder back into the next measurement makes the baseline oscillate.
        y = round(stand-stands-head)
        self.arrange(state, align, round(indent*zoom, 2), round(pitch*zoom, 2), pad+x-floor(x), head)
        document.setTextWidth(wide+2*pad+1)
        self.editor.setGeometry(floor(x), floor(y), ceil(wide+2*pad+1), ceil(document.size().height()+size*zoom*.35))

    def arrange(self, state, align, indent, pitch, left, top):
        """Set line height, alignment and margins. Does nothing while they stay the same."""
        document = self.editor.document()
        top = state.get("top_margin", 0) if top is None else top
        wanted = align, indent, pitch, round(left, 2), round(top, 2), document.blockCount()
        if state.get("arranged") == wanted:
            return
        state["arranged"], state["left_margin"], state["top_margin"] = wanted, left, top
        with QSignalBlocker(self.editor):
            cursor = QTextCursor(document)
            frame = document.rootFrame().frameFormat()
            frame.setMargin(0)
            frame.setLeftMargin(left)
            frame.setRightMargin(4)
            frame.setTopMargin(top)
            document.rootFrame().setFrameFormat(frame)
            layout = QTextBlockFormat()
            layout.setAlignment({"center": Qt.AlignmentFlag.AlignHCenter, "right": Qt.AlignmentFlag.AlignRight, "justify": Qt.AlignmentFlag.AlignJustify}.get(align, Qt.AlignmentFlag.AlignLeft))
            layout.setLineHeight(pitch, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.mergeBlockFormat(layout)
            layout = QTextBlockFormat()
            layout.setTextIndent(indent)
            cursor.setPosition(0)
            cursor.mergeBlockFormat(layout)

    def discard_edit(self):
        """Leave the open text box without committing it or undoing earlier work."""
        if self.editor:
            self.cancel_text()
            self.window.show_options()
            self.setFocus()
            self.update()
            self.window.notice("Current edit cancelled. Earlier changes are kept.")

    def cancel_text(self):
        editor, self.editor, state, self.editing = self.editor, None, self.editing, None
        if self.under:
            self.under = None
            for store in (self.cache, self.tiles):
                for key in [k for k in store if k[1]]:
                    del store[key]
        if editor:
            editor.hide()
            editor.deleteLater()
        return state

    def finish_text(self):
        """Apply typed text. On failure the text stays open so nothing is lost."""
        if not self.editor:
            return True
        text = self.editor.toPlainText()
        if self.editing.get("print"):
            styled = self.runs()
            self.editing["marks"] = [next((which//2 for at, length, which in styled if at <= m.start() < at+length), 0) for m in re.finditer(r"\S+", text)]
        if self.editing["mode"] in ("para","new","item") and not self.editing.get("scan"):
            rich = self.selection_runs()
            if self.editing["mode"]=="para":
                self.editing["rich"] = rich
            elif rich or "rich" in self.editing["meta"]:
                self.editing["meta"]["rich"] = rich
            if rich:
                self.editing["reopen"] = self.editing["styles"],self.runs()
        state = self.cancel_text()
        result = self.window.apply_text(state, text)
        if result is False:
            mode, index, box, meta = (state.pop(k) for k in ("mode", "index", "box", "meta"))
            state.pop("text")
            self.begin_text(mode, index, box, meta, text, **state)
            return False
        self.window.show_options()
        if not self.window.message.isActive():
            self.window.hint()
        self.update()
        return True

    def edit_item(self, index, item):
        _, box, meta, _ = item
        self.begin_text("item", index, box, meta, meta["text"], xref=item[0])

    def fill(self, index, field):
        """Fill a form field where it is on the page."""
        xref, box, kind, flags = field
        if kind == pdf.PDF_WIDGET_TYPE_SIGNATURE and xref in self.window.current.signature_names:
            self.window.check_signatures()
            return
        if flags & pdf.PDF_FIELD_IS_READ_ONLY:
            self.window.notice("This field is read-only.")
            return
        page = self.window.doc.pdf[index]
        widget = page.load_widget(xref)
        if kind == pdf.PDF_WIDGET_TYPE_TEXT and not flags & pdf.PDF_TX_FIELD_IS_PASSWORD:
            many = bool(flags & pdf.PDF_TX_FIELD_IS_MULTILINE)
            size = widget.text_fontsize or min(12, box.height*.65)
            meta = {"family": "Helvetica", "size": size, "bold": False, "italic": False, "color": [0, 0, 0]}
            self.begin_text("field", index, box, meta, str(widget.field_value or ""), xref=xref, multiline=many, most=widget.text_maxlen or 0)
        elif kind in (pdf.PDF_WIDGET_TYPE_CHECKBOX, pdf.PDF_WIDGET_TYPE_RADIOBUTTON):
            on = widget.on_state() or "Yes"
            checked = widget.field_value not in ("", "Off", False, None)
            radio = kind == pdf.PDF_WIDGET_TYPE_RADIOBUTTON
            self.window.set_field(xref, True if radio else "Off" if checked else on, index)
        elif kind in (pdf.PDF_WIDGET_TYPE_COMBOBOX, pdf.PDF_WIDGET_TYPE_LISTBOX):
            menu = QMenu(self)
            for choice in widget.choice_values or []:
                value = choice if isinstance(choice, str) else choice[0]
                action = menu.addAction(choice if isinstance(choice, str) else choice[1])
                action.setCheckable(True)
                action.setChecked(value == widget.field_value)
                action.triggered.connect(lambda _=False, v=value: self.window.set_field(xref, v, index))
            menu.exec(self.mapToGlobal(self.area_of(index, box).bottomLeft().toPoint()))
            menu.deleteLater()
        else:
            self.window.notice("This type of field can’t be filled here.")

    def next_field(self, step):
        state = self.editing
        index, xref = state["index"], state["xref"]
        if not self.finish_text():
            return
        fields = [f for f in self.details(index)["fields"]
                  if f[2] == pdf.PDF_WIDGET_TYPE_TEXT and not f[3] & pdf.PDF_FIELD_IS_READ_ONLY]
        fields.sort(key=lambda f: (round(f[1].y0/8), f[1].x0))
        place = next((i for i, f in enumerate(fields) if f[0] == xref), None)
        if place is not None and len(fields) > 1:
            target = fields[(place+step) % len(fields)]
            self.reveal(index, target[1])
            self.fill(index, target)

    # Painting

    def paintEvent(self, e):
        if not self.boxes or not self.window.doc:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        start, waiting = time.perf_counter(), False
        for index in self.visible(QRectF(e.rect())):
            box = self.boxes[index]
            p.setPen(Qt.PenStyle.NoPen)
            for spread, alpha in ((5, 8), (3, 14), (1, 26)):
                p.setBrush(QColor(0, 0, 0, alpha))
                p.drawRoundedRect(box.adjusted(-spread, -spread+2, spread, spread+2), 4, 4)
            try:
                waiting |= self.paint_page(p, index, QRectF(e.rect()).intersected(box), start)
            except Exception:
                p.fillRect(box, QColor("white"))
                p.setPen(QColor("#5f6368"))
                p.drawText(box, CENTER, "This page can’t be displayed.")
            p.save()
            p.translate(box.topLeft())
            p.scale(self.scale, self.scale)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint_marks(p, index)
            p.restore()
        self.paint_selection(p)
        p.end()
        if waiting:
            self.update()

    def paint_marks(self, p, index):
        blue, hair = QColor(BLUE), 1/self.scale
        state = self.editing
        if state and state.get("print") and state["index"] == index and state.get("first") is not None:
            cover = paragraphs.scan_cover(self.window.doc.pdf[index], state["item"], state["first"])
            if cover:
                p.fillRect(qrect(cover), QColor(*state["print"]["paper"]))
        finder = getattr(self.window, "find", None)
        if finder and finder.isVisible():
            for j, (number, hit) in enumerate(finder.hits):
                if number == index:
                    p.fillRect(qrect(hit), QColor(255, 140, 10, 135) if j == finder.current else QColor(255, 218, 0, 95))
        if self.review_word and self.review_word[0] == index:
            p.fillRect(qrect(self.review_word[1]), QColor(255, 160, 0, 110))
        said = self.said
        if said and said[0] == index:
            p.fillRect(qrect(said[1] + (-1.5, -1, 1.5, 1)), QColor(255, 200, 0, 120))
        if self.tool in ("Edit field", "Hand"):
            for xref, box, _, flags in self.details(index)["fields"]:
                active = self.over == ("field", index, xref)
                p.setBrush(QColor(0, 103, 192, 40 if active else 16))
                p.setPen(QPen(blue, hair, Qt.PenStyle.DashLine) if self.tool == "Edit field" else Qt.PenStyle.NoPen)
                p.drawRect(qrect(box))
        if self.tool == "Hand":
            for xref, box, kind, _ in self.details(index)["fields"]:
                if kind == pdf.PDF_WIDGET_TYPE_SIGNATURE:
                    self.paint_verdict(p, qrect(box), self.window.signature_at(xref))
        if self.tool == "Link":
            for box, link in self.details(index)["links"]:
                p.setBrush(QColor(0, 103, 192, 44 if self.over == ("link", index, link["xref"]) else 18))
                p.setPen(QPen(blue, hair, Qt.PenStyle.DashLine))
                p.drawRect(qrect(box))
        if self.over and self.over[0] == "picture" and self.over[1] == index:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(blue, 2*hair))
            p.drawRect(qrect(pdf.Rect(self.over[2])))
        if self.words and self.words[0] == index:
            for box in self.picked_lines():
                p.fillRect(qrect(box), QColor(0, 103, 192, 70))
        if self.over and self.over[0] == "item" and self.over[1] == index and self.selected != self.over[1:]:
            item = next((i for i in self.details(index)["items"] if i[0] == self.over[2]), None)
            if item:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(198, 40, 40, 150), hair))
                p.drawRect(qrect(item[1]))
        self.paint_gesture(p, index, blue, hair)

    def paint_verdict(self, p, box, item):
        """The result of the signature check, on the signature itself. It is never saved or printed."""
        if not item or min(box.width(), box.height()) < 4:
            return
        import certificates
        from trust import LOOKS
        result = certificates.verdict(item)
        glyph, color, back = LOOKS[result]
        p.save()
        # The same size on the screen at every zoom.
        p.translate(box.topLeft())
        p.scale(1/self.scale, 1/self.scale)
        font = QFont("Segoe UI")
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        text = certificates.VERDICTS[result]
        pill = QRectF(-1, -25, p.fontMetrics().horizontalAdvance(text)+34, 23)
        p.setPen(QPen(QColor(color), 1.2))
        p.setBrush(QColor(back))
        p.drawRoundedRect(pill, 6, 6)
        p.drawPixmap(QPointF(pill.x()+7, pill.y()+4), icon(glyph, color, 15).pixmap(15, 15))
        p.drawText(pill.adjusted(27, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(0, 0, box.width()*self.scale, box.height()*self.scale))
        p.restore()

    def paint_gesture(self, p, index, blue, hair):
        if self.tool in PLACED and self.mouse and self.mouse[0] == index and not self.overlay.isNull():
            p.setOpacity(1 if self.strokes else .55)
            p.drawPixmap(self.image_box(index), self.overlay, QRectF(self.overlay.rect()))
            p.setOpacity(1)
        if self.tool == "Tick" and self.mouse and self.mouse[0] == index and not self.over:
            self.paint_tick(p, qrect(self.tick_box(index, self.mouse[1])))
        if not self.strokes or not self.action or self.action["index"] != index or self.action["kind"] != "stroke":
            return
        box = QRectF(self.strokes[0], self.strokes[-1]).normalized()
        color = QColor(self.window.swatch.color)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, self.window.widthbox.value(), Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if self.tool == "Draw":
            p.drawPolyline(self.strokes)
        elif self.tool in ("Line", "Arrow"):
            p.drawLine(self.strokes[0], self.strokes[-1])
        elif self.tool in MARKUP:
            words = self.stroke_words()
            color.setAlphaF(.4)
            for area in [qrect(b) for b in self.picked_lines(words)] if words else [box]:
                p.fillRect(area, color)
        elif self.tool == "Oval":
            p.drawEllipse(box)
        elif self.tool == "Box":
            p.drawRect(box)
        elif self.tool not in PLACED:
            p.fillRect(box, QColor("white") if self.tool == "Whiteout" else
                       QColor(2, 14, 11, 205) if self.tool == "Redact" else QColor(198, 40, 40, 28))
            p.setPen(QPen(blue, hair, Qt.PenStyle.DashLine))
            p.drawRect(box)

    def paint_tick(self, p, box):
        """A pale preview of the mark, where a click would put it."""
        mark, color = self.window.tick["mark"], QColor(self.window.colors["Tick"])
        color.setAlphaF(.5)
        at = lambda x, y: QPointF(box.x()+x*box.width(), box.y()+y*box.height())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, .13*box.width(), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if mark == "Tick":
            p.drawPolyline([at(.12, .54), at(.4, .82), at(.88, .18)])
        elif mark == "Cross":
            p.drawLine(at(.17, .17), at(.83, .83))
            p.drawLine(at(.83, .17), at(.17, .83))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(box.adjusted(box.width()*.2, box.height()*.2, -box.width()*.2, -box.height()*.2))

    def paint_selection(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        action = self.action
        if action and action["kind"] in ("move", "resize", "span") and action.get("moved"):
            index, old, new = action["index"], action["box"], action["now"]
            image = self.image(index)
            ratio = image.width()/self.boxes[index].width()
            source = self.area_of(index, old).translated(-self.boxes[index].topLeft())
            target = self.area_of(index, new)
            p.setOpacity(.75)
            p.drawPixmap(target, image, QRectF(source.x()*ratio, source.y()*ratio, source.width()*ratio, source.height()*ratio))
            p.setOpacity(1)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(BLUE), 1.4))
            p.drawRect(target)
            return
        item = self.selected_item()
        if item:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(BLUE), 1.5))
            p.drawRect(self.area_of(self.selected[0], item[1]))
            if item[2]:
                p.setBrush(QColor("white"))
                for point in self.handles(self.selected[0], item[1]).values():
                    p.drawEllipse(point, 4.5, 4.5)

    # Mouse

    def image_box(self, index):
        """Where a picture or stamp would land, keeping its proportions."""
        W, H = self.sizes[index]
        ratio = self.overlay.width()/self.overlay.height()
        if self.strokes:
            rect = QRectF(self.strokes[0], self.strokes[-1]).normalized()
            anchor = self.strokes[0]
        else:
            rect, anchor = QRectF(), self.mouse[1]
        if max(rect.width(), rect.height()) < 4:
            # Real stamps are about 37 mm across, or 50 mm wide when rectangular.
            stamp = 105 if ratio < 1.3 else 130 if ratio < 2 else min(170, 40*ratio)
            sign = 30*ratio if self.small else 150
            width = min(W*.42, {"Sign": sign, "Stamp": stamp}.get(self.tool, self.wide or 260))
            height = min(H*.4, width/ratio)
            rect = QRectF(anchor.x()-height*ratio/2, anchor.y()-height/2, height*ratio, height)
        else:
            width = min(max(1., rect.width()), W, H*ratio)
            if rect.height() > 4:
                width = min(width, rect.height()*ratio)
            rect = QRectF(rect.x(), rect.y(), width, width/ratio)
        return QRectF(max(0, min(W-rect.width(), rect.x())), max(0, min(H-rect.height(), rect.y())), rect.width(), rect.height())

    def stroke_words(self):
        index = self.action["index"]
        first = self.word_at(index, self.strokes[0], 14)
        last = self.word_at(index, self.strokes[-1], 60)
        if first is None or last is None:
            return []
        return self.details(index)["words"][min(first, last):max(first, last)+1]

    def mousePressEvent(self, e):
        if not self.boxes:
            return
        self.setFocus()
        pos = e.position()
        if self.editor and not self.finish_text():
            return
        if e.button() == Qt.MouseButton.MiddleButton:
            self.start_pan(e)
            return
        if e.button() != LEFT:
            return
        win, tool = self.window, self.tool
        if tool == "Hand":
            handle = self.handle_at(pos)
            if handle:
                item = self.selected_item()
                self.action = dict(kind="resize", index=self.selected[0], xref=item[0], box=item[1], now=item[1],
                                   handle=handle, meta=item[2], start=pos)
                return
        index = self.page_at(pos)
        if not self.boxes[index].adjusted(-6, -6, 6, 6).contains(pos):
            self.choose()
            self.start_pan(e)
            return
        win.follow(index)
        point = self.to_page(index, pos)
        self.mouse = index, point
        if tool in ("Hand", "Edit"):
            item = self.item_at(index, point)
            if item and tool == "Edit" and (item[2] or {}).get("kind") == "Text":
                self.edit_item(index, item)
                return
            if item and tool == "Hand":
                self.choose(index, item[0])
                if item[2]:
                    self.action = dict(kind="move", index=index, xref=item[0], box=item[1], now=item[1], start=pos)
                return
        if tool == "Hand":
            field, link = self.field_at(index, point), self.link_at(index, point)
            self.choose()
            if field:
                self.fill(index, field)
            elif link:
                self.action = dict(kind="link", index=index, link=link, start=pos)
            else:
                word = self.word_at(index, point, 1.5)
                if word is None:
                    self.start_pan(e)
                else:
                    self.action = dict(kind="words", index=index, first=word, start=pos)
        elif tool == "Edit":
            span = self.find_span(index, point)
            if not span:
                picture = pictures.at(win.doc.pdf[index], point.x(), point.y())
                if picture:
                    self.over = "picture", index, tuple(picture["box"])
                    self.update()
                    win.picture_menu(index, picture, self.mapToGlobal(pos.toPoint()))
                elif not win.scan_help(index, point):
                    win.notice("No editable text here. Use Add text to type something new.")
            elif span["angle"] not in (0, win.doc.pdf[index].rotation):
                win.notice("Rotate the page until this text is horizontal, then try again.")
            else:
                self.action = dict(kind="span", index=index, span=span, box=span["display"], now=span["display"], start=pos)
        elif tool == "Text":
            win.new_text(index, point)
        elif tool == "Note":
            win.annotate(point)
        elif tool == "Tick":
            item = self.item_at(index, point)
            if item and item[3] == "Tick":
                win.change(lambda: objects.remove(win.doc.pdf, win.doc.pdf[index], item[0]))
            else:
                win.add_item(index, {"kind": "Tick", "mark": win.tick["mark"], "color": list(rgb(win.colors["Tick"]))}, self.tick_box(index, point), keep=True)
        elif tool == "Link" and self.link_at(index, point):
            win.edit_link(index, self.link_at(index, point))
        elif tool == "Edit field":
            field = self.field_at(index, point)
            if field:
                win.edit_form_properties(field[0])
            else:
                win.notice("Click an outlined form field, or add one with the other form tools.")
        else:
            self.strokes = [point]
            self.action = dict(kind="stroke", index=index, start=pos,
                               save_png=tool == "Snapshot" and bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            self.update()

    def start_pan(self, e):
        self.action = dict(kind="pan", last=e.globalPosition(), start=e.position())
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if not self.boxes:
            return
        pos, action = e.position(), self.action
        if not action or not e.buttons():
            self.hover(pos)
            return
        kind = action["kind"]
        if kind == "pan":
            delta = e.globalPosition()-action["last"]
            area = self.window.area
            area.verticalScrollBar().setValue(area.verticalScrollBar().value()-round(delta.y()))
            area.horizontalScrollBar().setValue(area.horizontalScrollBar().value()-round(delta.x()))
            action["last"] = e.globalPosition()
            return
        index = action["index"]
        point = self.to_page(index, pos)
        self.mouse = index, point
        if kind == "stroke":
            if self.tool == "Draw":
                self.strokes.append(point)
            else:
                if self.tool in ("Line", "Arrow") and e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    a = self.strokes[0]
                    point = QPointF(point.x(), a.y()) if abs(point.x()-a.x()) > abs(point.y()-a.y()) else QPointF(a.x(), point.y())
                self.strokes = [self.strokes[0], point]
        elif kind == "words":
            last = self.word_at(index, point, 100000)
            if last is not None and (action.get("moved") or (pos-action["start"]).manhattanLength() > 4):
                action["moved"] = True
                self.words = index, action["first"], last
        elif action.get("moved") or (pos-action["start"]).manhattanLength() > 4:
            action["moved"] = True
            shift = (pos-action["start"])/self.scale
            if kind == "resize":
                action["now"] = self.resized(action, shift, bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            elif kind in ("move", "span"):
                box, (W, H) = action["box"], self.sizes[index]
                # Keep a grabbable part on the page.
                dx = min(max(shift.x(), 12-box.x1), W-12-box.x0)
                dy = min(max(shift.y(), 12-box.y1), H-12-box.y0)
                action["now"] = box + (dx, dy, dx, dy)
        self.update()

    def resized(self, action, shift, free):
        box, (i, j) = action["box"], action["handle"]
        x0, y0, x1, y1 = box
        x0 += shift.x() if i == 0 else 0
        x1 += shift.x() if i == 2 else 0
        y0 += shift.y() if j == 0 else 0
        y1 += shift.y() if j == 2 else 0
        least = 8
        if x1-x0 < least:
            x0, x1 = (x1-least, x1) if i == 0 else (x0, x0+least)
        if y1-y0 < least:
            y0, y1 = (y1-least, y1) if j == 0 else (y0, y0+least)
        corner = i != 1 and j != 1
        if action["meta"]["kind"] in PLACED and corner and not free:
            factor = max((x1-x0)/box.width, (y1-y0)/box.height)
            w, h = box.width*factor, box.height*factor
            x0, x1 = (x1-w, x1) if i == 0 else (x0, x0+w)
            y0, y1 = (y1-h, y1) if j == 0 else (y0, y0+h)
        return pdf.Rect(x0, y0, x1, y1)

    def hover(self, pos):
        index = self.page_at(pos)
        inside = self.boxes[index].contains(pos)
        point = self.to_page(index, pos)
        old = self.over
        self.over, self.mouse = None, (index, point) if inside else None
        shape, tip = None, ""
        if self.tool == "Hand":
            handle = self.handle_at(pos)
            if handle:
                shape = {(0, 0): Qt.CursorShape.SizeFDiagCursor, (2, 2): Qt.CursorShape.SizeFDiagCursor,
                         (2, 0): Qt.CursorShape.SizeBDiagCursor, (0, 2): Qt.CursorShape.SizeBDiagCursor,
                         (1, 0): Qt.CursorShape.SizeVerCursor, (1, 2): Qt.CursorShape.SizeVerCursor}.get(handle, Qt.CursorShape.SizeHorCursor)
            elif inside:
                item, field, link = self.item_at(index, point), self.field_at(index, point), self.link_at(index, point)
                if item:
                    self.over = "item", index, item[0]
                    shape = Qt.CursorShape.SizeAllCursor if item[2] else Qt.CursorShape.PointingHandCursor
                elif field:
                    self.over = "field", index, field[0]
                    shape = Qt.CursorShape.IBeamCursor if field[2] == pdf.PDF_WIDGET_TYPE_TEXT else Qt.CursorShape.PointingHandCursor
                elif link:
                    shape, tip = Qt.CursorShape.PointingHandCursor, link.get("uri") or "Go to linked page"
                elif self.word_at(index, point, 1.5) is not None:
                    shape = Qt.CursorShape.IBeamCursor
            self.setCursor(shape or Qt.CursorShape.ArrowCursor)
        elif self.tool == "Edit" and inside:
            span = self.find_span(index, point)
            if span:
                self.over = "span", index, self.spans(index).index(span)
                self.setCursor(Qt.CursorShape.IBeamCursor)
            else:
                box = next((b for b in self.pictures(index) if b.contains(pdf.Point(point.x(), point.y()))), None)
                self.over = ("picture", index, tuple(box)) if box else None
                self.setCursor(Qt.CursorShape.PointingHandCursor if box else Qt.CursorShape.ArrowCursor)
        elif self.tool == "Edit field" and inside:
            field = self.field_at(index, point)
            self.over = ("field", index, field[0]) if field else None
            self.setCursor(Qt.CursorShape.PointingHandCursor if field else Qt.CursorShape.ArrowCursor)
        elif self.tool in ("Link", "Tick") and inside:
            item, link = self.item_at(index, point), self.link_at(index, point)
            if self.tool == "Link" and link:
                self.over, tip = ("link", index, link["xref"]), link.get("uri") or "Go to linked page"
            elif self.tool == "Tick" and item and item[3] == "Tick":
                self.over = "item", index, item[0]
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.over or self.tool == "Tick" else Qt.CursorShape.CrossCursor)
        self.setToolTip(tip)
        if old != self.over or self.tool in PLACED or self.tool == "Tick":
            self.update()

    def leaveEvent(self, e):
        self.mouse = self.over = None
        self.update()

    def mouseReleaseEvent(self, e):
        action, self.action = self.action, None
        if not action:
            return
        win, kind, pos = self.window, action["kind"], e.position()
        if kind == "pan":
            self.reset()
            return
        index = action["index"]
        if kind == "link":
            if (pos-action["start"]).manhattanLength() < 6:
                win.open_link(action["link"])
        elif kind == "words":
            win.show_options()
        elif kind in ("move", "resize"):
            if action.get("moved"):
                win.change(lambda: objects.place(win.doc.pdf, win.doc.pdf[index], action["xref"], action["now"]))
        elif kind == "span":
            if action.get("moved"):
                old, new = action["box"], action["now"]
                win.move_span(index, action["span"], (new.x0-old.x0, new.y0-old.y0))
            else:
                win.edit_span(index, action["span"], self.to_page(index, pos))
        elif kind == "stroke":
            self.action = action
            self.finish_stroke(index, self.to_page(index, pos), action["save_png"])
        self.update()

    def finish_stroke(self, index, point, save_png=False):
        win, tool = self.window, self.tool
        if tool == "Draw" or len(self.strokes) == 1:
            self.strokes.append(point)
        first, last = self.strokes[0], self.strokes[-1]
        points = [(q.x(), q.y()) for q in self.strokes]
        words = self.stroke_words() if tool in MARKUP else []
        target = self.image_box(index) if tool in PLACED else None
        self.strokes, self.action = [], None
        doc = win.doc
        tiny = max(abs(first.x()-last.x()), abs(first.y()-last.y())) < 2
        if tool in PLACED:
            win.place_picture(index, pdf.Rect(target.x(), target.y(), target.right(), target.bottom()))
        elif tiny and tool != "Draw":
            win.notice(TOOLS[tool][1])
        elif words:
            lines, color = self.picked_lines(words), rgb(win.swatch.color)
            win.change(lambda: objects.mark_text(doc.page, tool, lines, color))
        elif tool == "Link":
            win.new_link(index, [pdf.Rect(*points[0], *points[-1]).normalize()])
        elif tool == "Snapshot" and save_png:
            win.copy_area(pdf.Rect(*points[0], *points[-1]).normalize(), save=True)
        elif tool in ("Crop", "Redact", "Snapshot", "Text field", "Checkbox", "Drop-down"):
            win.extra_area(tool, pdf.Rect(*points[0], *points[-1]).normalize(), rgb(win.swatch.color), win.widthbox.value())
        else:
            if tool in ("Underline", "Strike"):
                y = max(first.y(), last.y()) if tool == "Underline" else (first.y()+last.y())/2
                points, kind = [(first.x(), y), (last.x(), y)], "Line"
            else:
                kind = tool
            if kind not in ("Draw", "Line", "Arrow") and min(abs(first.x()-last.x()), abs(first.y()-last.y())) < 1:
                win.notice(TOOLS[tool][1])
                return
            meta, box = objects.shape(kind, points, rgb(win.swatch.color), win.widthbox.value())
            win.add_item(index, meta, box, keep=tool not in ONCE)

    def mouseDoubleClickEvent(self, e):
        if e.button() != LEFT or not self.boxes:
            return
        if self.tool != "Hand":
            self.mousePressEvent(e)
            return
        index = self.page_at(e.position())
        point = self.to_page(index, e.position())
        item = self.item_at(index, point)
        self.action = None
        if item and (item[2] or {}).get("kind") == "Text":
            self.edit_item(index, item)
        elif item and (item[2] or {}).get("kind")=="Table":
            self.window.table(index,item)
        elif item and item[3] == "Text":
            self.window.annotate(point)
        elif not item:
            span = self.find_span(index, point)
            word = self.word_at(index, point, 1.5)
            if span and span["angle"] in (0, self.window.doc.pdf[index].rotation):
                self.words = None
                self.window.edit_span(index, span, point)
            elif word is not None:
                self.words = index, word, word
                self.window.show_options()
            else:
                self.window.follow(index)
                self.window.read_at(index, point)
        self.update()

    def contextMenuEvent(self, e):
        if not self.boxes or not self.finish_text():
            return
        win = self.window
        pos = QPointF(e.pos())
        index = self.page_at(pos)
        point = self.to_page(index, pos)
        win.follow(index)
        item, link = self.item_at(index, point), self.link_at(index, point)
        menu = QMenu(self)
        if item:
            self.choose(index, item[0])
            if (item[2] or {}).get("kind") == "Text":
                menu.addAction(icon("Pencil"), "Edit text", lambda: self.edit_item(index, item))
            if item[2]:
                menu.addAction(icon("Copy"), "Duplicate", win.duplicate_item)
                if len(self.boxes) > 1:
                    menu.addAction(icon("Files"), "Put on more pages…", win.spread_item)
                if item[2].get("set"):
                    menu.addAction(icon("Trash2"), "Delete from all pages", win.delete_set)
            menu.addAction(icon("Trash2"), "Delete", win.delete_item)
        elif link:
            menu.addAction(icon("ExternalLink"), "Open link", lambda: win.open_link(link))
            if link.get("uri"):
                menu.addAction(icon("Copy"), "Copy address", lambda: win.copy_address(link))
            if link["kind"] in (pdf.LINK_URI, pdf.LINK_GOTO):
                menu.addAction(icon("Link"), "Change link…", lambda: win.edit_link(index, link))
            menu.addAction(icon("Trash2"), "Remove link", lambda: win.remove_link(index, link))
        elif self.words:
            menu.addAction(icon("Copy"), "Copy text", win.copy_selection)
            menu.addAction(icon("Link"), "Add link…", win.link_selection)
            for mode in MARKUP:
                menu.addAction(icon(TOOLS[mode][0]), {"Strike": "Strike out"}.get(mode, mode), lambda m=mode: win.mark_selection(m))
        else:
            menu.addAction(icon("Type"), "Add text here", lambda: win.new_text(index, point))
            menu.addAction(icon("StickyNote"), "Add a comment here", lambda: win.annotate(point))
            menu.addAction(icon("Clipboard"), "Paste", win.paste)
            menu.addSeparator()
            menu.addAction(icon("TextSelect"), "Select all text on this page", self.select_all)
            menu.addAction(icon("RotateCw"), "Rotate page", win.rotate)
        menu.exec(e.globalPos())
        menu.deleteLater()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.window.zoom(1.15 if e.angleDelta().y() > 0 else 1/1.15, anchor=e.position())
            e.accept()
        else:
            e.ignore()

    def keyPressEvent(self, e):
        win, key = self.window, e.key()
        keys = QKeySequence.StandardKey
        arrows = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if not win.doc:
            super().keyPressEvent(e)
        elif e.matches(keys.Copy):
            win.copy_selection()
        elif e.matches(keys.Paste):
            win.paste()
        elif e.matches(keys.SelectAll):
            self.select_all()
        elif self.selected and key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            win.delete_item()
        elif self.selected and key == Qt.Key.Key_D and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            win.duplicate_item()
        elif self.selected and key in arrows and (self.selected_item() or (0, 0, None))[2]:
            step = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            index, (xref, box, _, _) = self.selected[0], self.selected_item()
            x, y = arrows[key]
            win.change(lambda: objects.place(win.doc.pdf, win.doc.pdf[index], xref, box + (x*step, y*step, x*step, y*step)))
        else:
            super().keyPressEvent(e)
