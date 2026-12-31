"""The floating bar with options for the current tool or selected item."""
from PySide6.QtCore import QPoint, QRect, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QCheckBox, QComboBox, QDoubleSpinBox, QSpinBox, QGraphicsDropShadowEffect

import objects
from widgets import BLUE, MUTED, Swatch, button, hbox, label, rgb, rule

SHAPED = ("Draw", "Line", "Arrow", "Box", "Oval", "Underline", "Strike")
COLORED = SHAPED + ("Highlight", "Tick")


class Options(QFrame):
    def __init__(self, window):
        super().__init__(window.area)
        self.win = window
        self.mode = None
        self.setObjectName("options")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 60))
        self.setGraphicsEffect(shadow)
        row = hbox(self, (10, 6, 10, 6), 6)
        self.title = label("", 13, MUTED, 600)
        self.family = QComboBox()
        self.family.setAccessibleName("Font")
        self.family.setMaximumWidth(170)
        self.family.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.family.setMinimumContentsLength(12)
        self.size = QDoubleSpinBox()
        self.size.setRange(1, 500)
        self.size.setDecimals(1)
        self.size.setSuffix(" pt")
        self.size.setKeyboardTracking(False)
        self.size.setAccessibleName("Text size")
        self.bold = button("", "Bold", None, "Bold")
        self.italic = button("", "Italic", None, "Italic")
        self.underline = button("", "Underline", lambda:window.canvas.format_selection("underline"),"Underline selection (Ctrl+U)")
        self.bold.setToolTip("Bold selection (Ctrl+B)")
        self.italic.setToolTip("Italic selection (Ctrl+I)")
        for item in (self.bold, self.italic):
            item.setCheckable(True)
            item.clicked.connect(self.changed)
        self.swatch = Swatch(BLUE)
        self.swatch.picked.connect(self.changed)
        self.width_ = QSpinBox()
        self.width_.setRange(1, 32)
        self.width_.setValue(2)
        self.width_.setSuffix(" pt")
        self.width_.setToolTip("Line thickness")
        self.width_.setAccessibleName("Line thickness")
        self.width_.setKeyboardTracking(False)
        self.copy = button("Copy", "Copy", window.copy_selection, "Copy text  (Ctrl+C)")
        self.high = button("Highlight", "Highlighter", lambda: window.mark_selection("Highlight"))
        self.under = button("", "Underline", lambda: window.mark_selection("Underline"), "Underline")
        self.strike = button("", "Strikethrough", lambda: window.mark_selection("Strike"), "Strike out")
        self.link = button("Link", "Link", window.link_selection, "Make these words open a website or page")
        self.mark = QComboBox()
        self.mark.addItems(objects.TICKS)
        self.mark.setAccessibleName("Mark")
        self.mark.setToolTip("Tick, cross or dot")
        self.mark.currentIndexChanged.connect(self.changed)
        self.edit = button("Edit", "Pencil", window.edit_selected, "Edit text")
        self.twin = button("", "Copy", window.duplicate_item, "Duplicate  (Ctrl+D)")
        self.more = button("More pages", "Files", window.spread_item, "Put the same item on other pages")
        self.bin = button("", "Trash2", window.delete_item, "Delete  (Del)")
        self.whole = QCheckBox("Whole paragraphs")
        self.whole.setToolTip("Turn off to change one line at a time")
        self.whole.toggled.connect(window.set_whole)
        self.swap = button("Find and replace", "Search", window.show_replace, "Find and replace  (Ctrl+H)")
        self.line = rule(True)
        self.lines = button("Edit more lines", None, window.edit_scan_lines,
                            "Edit consecutive lines or wrap a scanned paragraph")
        self.cancel_edit = button("Cancel edit", None, window.canvas.discard_edit,
                                  "Discard only the current typing and keep earlier changes")
        self.done = button("Done", "Check", window.canvas.finish_text, "Finish typing  (Esc)", "primary")
        self.all = [self.title, self.whole, self.swap, self.mark, self.family, self.size, self.bold, self.italic, self.underline, self.swatch, self.width_,
                    self.copy, self.high, self.under, self.strike, self.link, self.line, self.edit, self.twin, self.more, self.bin, self.lines, self.cancel_edit, self.done]
        for item in self.all:
            row.addWidget(item)
        self.family.currentIndexChanged.connect(self.changed)
        self.size.valueChanged.connect(self.changed)
        self.width_.valueChanged.connect(self.changed)
        self.hide()

    def meta(self):
        return {"family": self.family.currentData() or "Helvetica", "size": self.size.value(),
                "bold": self.bold.isChecked(), "italic": self.italic.isChecked(), "color": list(rgb(self.swatch.color))}

    def load_text(self, meta, original=False):
        blocks = [QSignalBlocker(w) for w in (self.family, self.size, self.bold, self.italic)]
        self.family.clear()
        if original:
            self.family.addItem("Original font", "Original")
        for name, key in (("Sans serif", "Helvetica"), ("Serif", "Times"), ("Typewriter", "Courier")):
            self.family.addItem(name, key)
        if not original:
            for name in objects.system_families():
                self.family.addItem(name,name)
        self.family.setCurrentIndex(max(0, self.family.findData(meta["family"])))
        self.size.setValue(meta["size"])
        self.bold.setChecked(meta["bold"])
        self.italic.setChecked(meta["italic"])
        self.swatch.set_color(objects.hexcolor(meta["color"]))
        del blocks

    def refresh(self):
        """Show the controls that apply right now."""
        canvas, shown = self.win.canvas, []
        text = [self.family, self.size, self.bold, self.italic, self.swatch]
        self.mode = None
        item = canvas.selected_item() if self.win.doc else None
        if not self.win.doc:
            pass
        elif canvas.editing:
            if canvas.editing["mode"] == "field":
                shown = [self.title, self.done]
                self.title.setText("Tab moves to the next field")
            elif canvas.editing.get("scan"):
                shown = [self.title, self.done]
                shown.insert(1, self.lines)
                self.title.setText("Scanned text")
            else:
                self.mode, shown = "editor", text + [self.underline, self.line, self.done]
                self.load_text(canvas.editing["meta"], canvas.editing["mode"] in ("span", "para"))
        elif item:
            kind, meta = item[3], item[2]
            if kind == "Text" and meta:
                self.mode, shown = "item", text + [self.line, self.edit]
                self.load_text(meta)
            elif meta and kind in COLORED:
                self.mode, shown = "item", [self.swatch, self.line]
                self.swatch.set_color(objects.hexcolor(meta["color"]))
                if kind in SHAPED:
                    with QSignalBlocker(self.width_):
                        self.width_.setValue(round(meta.get("width", 2)))
                    shown.insert(1, self.width_)
                if kind == "Tick":
                    self.load_mark(meta.get("mark", "Tick"))
                    shown.insert(0, self.mark)
            else:
                shown = [self.title]
                self.title.setText({"Sign": "Signature", "StrikeOut": "Strikeout", "Whiteout": "White out",
                                    "Text": "Comment"}.get(kind, kind))
            shown = shown + ([self.twin] if meta else []) + ([self.more] if meta and len(self.win.doc.pdf) > 1 else []) + [self.bin]
        elif canvas.words:
            shown = [self.copy, self.high, self.under, self.strike, self.link]
        elif canvas.tool == "Edit":
            shown = [self.title, self.whole, self.swap]
            self.title.setText("Click text or a picture")
            with QSignalBlocker(self.whole):
                self.whole.setChecked(self.win.whole)
        elif canvas.tool == "Text":
            self.mode, shown = "tool", text
            self.load_text(self.win.text_style)
        elif canvas.tool in COLORED:
            self.mode, shown = "tool", [self.title, self.swatch]
            self.title.setText(canvas.tool if canvas.tool != "Draw" else "Pen")
            self.swatch.set_color(self.win.colors[canvas.tool])
            if canvas.tool in SHAPED:
                with QSignalBlocker(self.width_):
                    self.width_.setValue(self.win.widths.get(canvas.tool, 2))
                shown.append(self.width_)
            if canvas.tool == "Tick":
                self.load_mark(self.win.tick["mark"], self.win.tick["size"])
                shown = [self.mark, self.size, self.swatch]
        if canvas.editing:
            shown.append(self.cancel_edit)
        for widget in self.all:
            widget.setVisible(widget in shown)
        self.setVisible(bool(shown))
        self.place()

    def load_mark(self, mark, size=None):
        with QSignalBlocker(self.mark), QSignalBlocker(self.size):
            self.mark.setCurrentText(mark)
            if size:
                self.size.setValue(size)

    def place(self):
        if not self.isHidden():
            self.adjustSize()
            area = self.parentWidget()
            x, y = max(6, (area.width()-self.width())//2), max(6, area.height()-self.height()-20)
            # Use the top of the page area when the bar would cover the active item.
            canvas, item, busy = self.win.canvas, None, None
            if canvas.editor:
                busy = canvas.editor.geometry()
            elif self.win.doc and canvas.boxes:
                item = canvas.selected_item()
                busy = canvas.area_of(canvas.selected[0], item[1]).toRect() if item else None
            if busy:
                busy.translate(canvas.mapTo(area, QPoint(0, 0)))
                if busy.adjusted(-12, -12, 12, 12).intersects(QRect(x, y, self.width(), self.height())):
                    y = 14
            self.move(x, y)
            self.raise_()

    def changed(self, *_):
        canvas = self.win.canvas
        if self.mode == "editor" and canvas.editing:
            if self.sender() in (self.bold,self.italic) and canvas.editor.textCursor().hasSelection():
                canvas.format_selection("bold" if self.sender() is self.bold else "italic")
                self.load_text(canvas.editing["meta"],canvas.editing["mode"] in ("span","para"))
                return
            canvas.editing["meta"].update(self.meta())
            if canvas.editing["mode"] == "new":
                self.win.text_style = self.meta()
            canvas.style_editor()
            if not self.size.hasFocus():
                canvas.editor.setFocus()
        elif self.mode == "item":
            item = canvas.selected_item()
            if not item:
                return
            index, (xref, box, meta, kind) = canvas.selected[0], item
            style = self.meta() if kind == "Text" else {"color": list(rgb(self.swatch.color))}
            if kind in SHAPED:
                style["width"] = self.width_.value()
            if kind == "Tick":
                style["mark"] = self.mark.currentText()
            if any(meta.get(k) != v for k, v in style.items()):
                doc = self.win.doc
                self.win.change(lambda: objects.place(doc.pdf, doc.pdf[index], xref, box, style))
        elif self.mode == "tool":
            if canvas.tool == "Text":
                self.win.text_style = self.meta()
            else:
                if canvas.tool == "Tick":
                    self.win.tick = {"mark": self.mark.currentText(), "size": self.size.value()}
                self.win.colors[canvas.tool] = self.swatch.color
                self.win.widths[canvas.tool] = self.width_.value()
