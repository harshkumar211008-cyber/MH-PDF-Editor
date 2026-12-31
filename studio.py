"""Desktop tools for document-wide edits, forms and printing."""
from pathlib import Path
from math import ceil,sqrt
from time import monotonic
import re
import pymupdf as pdf
from PySide6.QtCore import Qt, QSize, QRectF, QTimer, QMimeData, QSaveFile, QIODevice
from PySide6.QtGui import QPainter, QIcon, QTransform, QImage
from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog
from PySide6.QtWidgets import (
    QApplication, QDialog, QFormLayout, QLineEdit, QComboBox, QSpinBox,
    QListWidget, QListWidgetItem, QAbstractItemView, QProgressDialog, QMessageBox,
    QFileDialog, QInputDialog, QWidget, QCheckBox, QPlainTextEdit, QScrollArea)
from widgets import label, button, vbox, hbox, Swatch, rgb, MUTED, INK, icon
from document import page_range
from operations import rearrange, compress, page_label
import reading
import ocr_review
from canvas import render, TOOLS
import joined
import objects
import theme
from desktop_workflow import Workflow
from trust import Trust


def svg_icon(name,color):
    """An icon in an exact color, for bars that look the same in dark mode."""
    from widgets import ICONS,svg
    return svg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
               f'stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>'.encode(),18)


class Sheet(QDialog):
    def __init__(self, parent, title, tip="", width=460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.col = vbox(self,(24,20,24,20),15)
        self.col.addWidget(label(title,21,INK,600))
        if tip:
            info = label(tip,13,MUTED)
            info.setWordWrap(True)
            self.col.addWidget(info)
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(19)
        self.form.setVerticalSpacing(10)
        self.col.addLayout(self.form)

    def choice(self, name, values):
        control = QComboBox()
        control.addItems(values)
        self.form.addRow(name,control)
        return control

    def number(self, name, initial, low, high, suffix=""):
        control = QSpinBox()
        control.setRange(low, high)
        control.setValue(initial)
        control.setSuffix(suffix)
        self.form.addRow(name,control)
        return control

    def pages(self, current=False):
        doc = self.parent().doc
        self.range = QLineEdit(str(doc.index+1) if current else f"1-{len(doc.pdf)}")
        self.range.setToolTip("Use page numbers and ranges, for example 1, 3-5")
        self.form.addRow("Pages",self.range)

    def finish(self, title="Apply"):
        actions = hbox(gap=10)
        actions.addStretch()
        actions.addWidget(button("Cancel",None,self.reject))
        self.apply = button(title,"Check",self.accept,style="primary")
        self.apply.setDefault(True)
        actions.addWidget(self.apply)
        self.col.addLayout(actions)

    def accept(self):
        if hasattr(self,"range"):
            try:
                self.selection = page_range(self.range.text(),len(self.parent().doc.pdf))
            except ValueError as exc:
                QMessageBox.warning(self,self.windowTitle(),str(exc))
                return
        super().accept()


class PageGrid(QListWidget):
    def relocate(self, target):
        rows = sorted(self.row(item) for item in self.selectedItems())
        if not rows:
            return
        target -= sum(row < target for row in rows)
        taken = [self.takeItem(row) for row in reversed(rows)]
        self.clearSelection()
        for offset,item in enumerate(reversed(taken)):
            self.insertItem(target+offset,item)
            item.setSelected(True)
        self.scrollToItem(self.item(target))

    def step(self,delta):
        rows = [self.row(item) for item in self.selectedItems()]
        if rows:
            self.relocate(max(0,min(rows)-1) if delta<0 else min(self.count(),max(rows)+2))

    def dropEvent(self,event):
        if event.source() is not self:
            event.ignore()
            return
        target = self.itemAt(event.position().toPoint())
        index = self.count()
        if target is not None:
            index = self.row(target)
            if event.position().x()>self.visualItemRect(target).center().x():
                index += 1
        self.relocate(index)
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()


class Organizer(Sheet):
    def __init__(self, parent):
        super().__init__(parent,"Organize pages",
            "Drag pages into order. Use Ctrl or Shift to select several pages.",704)
        self.resize(795,555)
        self.angles = {}
        bar = hbox(gap=8)
        self.grid = PageGrid()
        bar.addWidget(button("Select all","CheckCheck",self.grid.selectAll))
        bar.addStretch()
        bar.addWidget(button("Earlier","ArrowLeft",lambda:self.grid.step(-1),style="outline"))
        bar.addWidget(button("Later","ArrowRight",lambda:self.grid.step(1),style="outline"))
        bar.addWidget(button("Rotate","RotateCw",self.turn,style="outline"))
        bar.addWidget(button("Remove","Trash2",self.remove,style="outline"))
        self.col.addLayout(bar)
        self.grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid.setMovement(QListWidget.Movement.Snap)
        self.grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.grid.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.grid.setIconSize(QSize(105,125))
        self.grid.setGridSize(QSize(137,165))
        self.grid.setStyleSheet(theme.sheet("QListWidget{background:#f2f2f2;border-radius:10px;padding:8px} QListWidget::item{padding:6px;} QListWidget::item:selected{background:#00fcbc;color:#0a4436;border-radius:6px}"))
        self.col.addWidget(self.grid,1)
        for i in range(len(parent.doc.pdf)):
            item = QListWidgetItem(f"Page {i+1}",self.grid)
            item.setData(Qt.ItemDataRole.UserRole,i)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
        self.grid.setCurrentRow(parent.doc.index)
        self.finish("Apply changes")
        self.pending = [self.grid.item(i) for i in range(self.grid.count())]
        self.queue = QTimer(self,interval=12)
        self.queue.timeout.connect(self.thumbnail)
        self.queue.start()

    def thumbnail(self):
        if self.pending:
            item = self.pending.pop(0)
            if item.listWidget() is self.grid and item.icon().isNull():
                self.preview(item)
            return
        self.queue.stop()

    def preview(self,item):
        i = item.data(Qt.ItemDataRole.UserRole)
        try:
            page = self.parent().doc.pdf[i]
            pix = render(page,225/max(page.rect.width,page.rect.height))
            item.setIcon(QIcon(pix.transformed(QTransform().rotate(self.angles.get(i,0)))))
        except Exception:
            item.setIcon(icon("FileText"))

    def turn(self):
        for item in self.grid.selectedItems():
            i = item.data(Qt.ItemDataRole.UserRole)
            self.angles[i] = (self.angles.get(i,0)+90)%360
            self.preview(item)

    def remove(self):
        selected = self.grid.selectedItems()
        if len(selected)==self.grid.count():
            QMessageBox.information(self,"Organize pages","Keep at least one page.")
            return
        for item in selected:
            self.grid.takeItem(self.grid.row(item))

    def order(self):
        return [self.grid.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.grid.count())]


class FindBar(QWidget):
    def __init__(self,window):
        super().__init__()
        self.win = window
        self.setObjectName("bar")
        col = vbox(self,(16,5,15,6),6)
        self.row = hbox(gap=8)
        col.addLayout(self.row)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Find text in this PDF")
        self.query.setClearButtonEnabled(True)
        self.query.addAction(icon("Search"),QLineEdit.ActionPosition.LeadingPosition)
        self.row.addWidget(self.query,1)
        self.counter = label("",13,MUTED)
        self.counter.setAccessibleName("Search results")
        self.row.addWidget(self.counter)
        self.row.addWidget(button("","ChevronUp",lambda:self.jump(-1),"Previous match"))
        self.row.addWidget(button("","ChevronDown",lambda:self.jump(1),"Next match"))
        self.toggle = button("Replace","Pencil",lambda:self.show_replace(self.lower.isHidden()),"Find and replace  (Ctrl+H)")
        self.advanced = button("Advanced",None,window.advanced_search,"Search page text, comments, bookmarks and forms  (Ctrl+Shift+F)")
        self.row.addWidget(self.advanced)
        self.row.addWidget(self.toggle)
        self.row.addWidget(button("Copy page text","Clipboard",self.copy))
        self.row.addWidget(button("","X",self.dismiss,"Close search"))
        self.lower = QWidget()
        row = hbox(self.lower,(0,0,0,0),8)
        self.new = QLineEdit()
        self.new.setPlaceholderText("Replace with")
        self.new.setAccessibleName("Replace with")
        row.addWidget(self.new,1)
        self.case = QCheckBox("Match case")
        self.exact = QCheckBox("Whole words")
        for box in (self.case,self.exact):
            box.toggled.connect(self.invalidate)
            row.addWidget(box)
        self.one = button("Replace",None,self.replace_one,"Replace the highlighted match","outline")
        self.every = button("Replace all",None,self.preview_replace,"Preview and choose matches before replacing","outline")
        row.addWidget(self.one)
        row.addWidget(self.every)
        col.addWidget(self.lower)
        self.lower.hide()
        self.wanted = None
        self.query.returnPressed.connect(lambda:self.jump(1))
        self.new.returnPressed.connect(self.replace_one)
        self.timer = QTimer(self,interval=1)
        self.timer.timeout.connect(self.scan)
        self.debounce = QTimer(self,interval=230,singleShot=True)
        self.debounce.timeout.connect(self.begin)
        self.query.textChanged.connect(self.invalidate)
        self.dismiss()

    def show_replace(self,shown):
        self.lower.setVisible(shown)
        if shown and self.query.text():
            self.new.setFocus()

    def finder(self):
        import paragraphs
        return paragraphs.pattern(self.query.text(),self.case.isChecked(),self.exact.isChecked())

    def fits(self,page,box):
        """Apply Match case and Whole words to a search hit."""
        if not (self.case.isChecked() or self.exact.isChecked()):
            return True
        around = pdf.Rect(box.x0-box.height*.35,box.y0,box.x1+box.height*.35,box.y1) if self.exact.isChecked() else box
        text = " ".join(page.get_text("text",clip=around).split())
        return bool(self.finder().search(text))

    @staticmethod
    def replaced_styles(meta, find, new, starts, only):
        """Replacement inherits the first letter's style. Move later runs with the text."""
        original = meta["text"]
        styles = [None]*len(original)
        for at,length,style in meta["rich"]:
            if 0 <= at < at+length <= len(original):
                styles[at:at+length] = [style]*length
        shifted, cursor = [], 0
        for match in find.finditer(original):
            if starts is not None and match.start() not in starts:
                continue
            shifted.extend(styles[cursor:match.start()])
            shifted.extend([styles[match.start()]]*len(new))
            cursor = match.end()
            if only is not None:
                break
        shifted.extend(styles[cursor:])
        runs = []
        for i,style in enumerate(shifted):
            if style:
                if runs and runs[-1][0]+runs[-1][1]==i and runs[-1][2]==style:
                    runs[-1][1] += 1
                else:
                    runs.append([i,1,style])
        return runs

    def replace_marks(self,number,find,new,only=None,selected=None):
        """Replace inside text that was added with this editor."""
        doc,count = self.win.doc.pdf,0
        page = doc[number]
        for xref,box,meta,_ in objects.listing(doc,page):
            if not meta or meta["kind"]!="Text" or only is not None and not box.intersects(only):
                continue
            if selected is None:
                text,made = find.subn(lambda _:new,meta["text"],count=1 if only is not None else 0)
            else:
                starts = selected.get(("mark",xref,meta["text"]),())
                if not starts:
                    continue
                text = find.sub(lambda m:new if m.start() in starts else m.group(),meta["text"])
                made = len(starts)
            if made:
                if text.strip():
                    update = {"text":text}
                    if meta.get("rich"):
                        update["rich"] = self.replaced_styles(meta,find,new,starts if selected is not None else None,only)
                    objects.place(doc,doc[number],xref,box,update)
                else:
                    objects.remove(doc,doc[number],xref)
                count += made
        return count

    def ready(self):
        if self.timer.isActive() or self.debounce.isActive() or not self.query.text().strip():
            return False
        if not self.hits:
            self.counter.setText("No matches")
        return bool(self.hits)

    def replace_one(self):
        import paragraphs
        if not self.win.doc or not self.win.canvas.finish_text() or not self.ready():
            return
        place = self.current
        number,box = self.hits[place]
        find,new = self.finder(),self.new.text()
        def run():
            done,failed = paragraphs.replace_page(self.win.doc.pdf,number,find,new,only=box)
            done = done or self.replace_marks(number,find,new,box)
            if not done:
                raise ValueError(failed[0][1] if failed else "This match can’t be changed here. It may be in a form field or a comment, or turned sideways.")
        self.wanted = place
        if self.win.change(run):
            self.win.notice("Replaced. Press Ctrl+Z to undo.")
        else:
            self.wanted = None

    def preview_replace(self):
        from replace_preview import ReplacePreview
        if not self.win.doc or not self.win.canvas.finish_text() or not self.ready():
            return
        dialog = ReplacePreview(self)
        try:
            if not dialog.exec() or not dialog.complete:
                return
            if (self.win.doc is not dialog.model or self.win.doc.rev != dialog.rev
                    or self.finder() != dialog.pattern or self.new.text() != dialog.new):
                self.win.notice("The document or search changed. Review the matches again.")
                return
            selected = dialog.selection()
            if selected:
                self.replace_all(selected)
        finally:
            dialog.timer.stop()
            dialog.deleteLater()

    def replace_all(self, selected=None):
        import paragraphs
        if not self.win.doc or not self.win.canvas.finish_text() or not self.ready():
            return
        find,new = self.finder(),self.new.text()
        pages = sorted(selected) if selected is not None else sorted({page for page,_ in self.hits})
        total,skip,result = len(pages),set(),{}
        progress = QProgressDialog("Replacing…","Cancel",0,total,self.win)
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setMinimumDuration(400)
        progress.setAutoReset(False)
        def run():
            count,failed,cache = 0,[],{}
            for n,number in enumerate(pages):
                progress.setValue(n)
                if progress.wasCanceled():
                    raise ValueError("Replacing was cancelled. Nothing was changed.")
                choices = None if selected is None else selected[number]
                done,bad = paragraphs.replace_page(self.win.doc.pdf,number,find,new,skip,cache=cache,selected=choices)
                count += done+self.replace_marks(number,find,new,selected=choices)
                failed += [(number,reason) for _,reason in bad]
            result.update(count=count,failed=failed)
            if not count:
                raise ValueError("Nothing could be replaced. "+(failed[0][1] if failed else "The matches may be in form fields or comments, or turned sideways."))
        def attempt():
            # Leave out text that overlaps other content, and start again from a clean copy.
            old = self.win.doc.snapshot()
            while True:
                try:
                    return run()
                except paragraphs.Unsafe as exc:
                    if len(skip)>=25:
                        raise
                    skip.add(exc.item)
                    self.win.doc.restore(old)
        try:
            done = self.win.change(attempt)
        finally:
            progress.close()
            progress.deleteLater()
        if done:
            count,failed = result["count"],result["failed"]
            text = f"Replaced {count} match{'es' if count!=1 else ''}."
            if failed:
                where = ", ".join(str(p+1) for p in sorted({p for p,_ in failed})[:8])
                QMessageBox.information(self.win,"Replace all",f"{text}\n\n{len(failed)} place{'s were' if len(failed)!=1 else ' was'} left unchanged on page {where}. {failed[0][1]}")
            self.win.notice(text+" Press Ctrl+Z to undo.")

    def copy(self):
        text = joined.clean(self.win.doc.page.get_text(sort=True)).strip()
        if text:
            QApplication.clipboard().setText(text)
            self.win.notice("Page text copied.")
        else:
            self.win.notice("No selectable text. Use Recognize text for scanned pages.")

    def invalidate(self):
        self.timer.stop()
        self.debounce.stop()
        self.hits = []
        self.current = -1
        self.counter.clear()
        self.win.canvas.update()
        if self.isVisible() and self.query.text().strip():
            self.debounce.start()

    def dismiss(self):
        self.hide()
        self.query.clear()
        self.invalidate()

    def begin(self):
        self.cursor = 0
        self.timer.start()

    def scan(self):
        doc = self.win.doc
        if not doc or not self.isVisible():
            self.timer.stop()
            return
        try:
            words = self.query.text().strip()
            # Search several inexpensive pages per timer tick, yielding for input.
            deadline = monotonic()+.008
            while self.cursor < len(doc.pdf):
                page = doc.pdf[self.cursor]
                for box in page.search_for(words) or joined.find(page,words):
                    if self.fits(page,box):
                        self.hits.append((self.cursor,(box*page.rotation_matrix).normalize()))
                self.cursor += 1
                if monotonic() >= deadline:
                    break
            if self.cursor == len(doc.pdf):
                self.timer.stop()
                if self.wanted is not None and self.hits:
                    # After replacing one match, continue with the next.
                    self.current = min(self.wanted,len(self.hits))-1
                self.wanted = None
                self.jump(1)
            else:
                self.counter.setText(f"Searching page {self.cursor}…")
        except Exception as exc:
            self.timer.stop()
            self.win.error(exc)

    def jump(self,amount):
        if self.timer.isActive() or self.debounce.isActive():
            return
        if not self.hits:
            self.counter.setText("No matches")
            return
        self.current = (self.current+amount)%len(self.hits)
        page,box = self.hits[self.current]
        self.counter.setText(f"{self.current+1} of {len(self.hits)}")
        self.win.go(page)
        self.win.canvas.reveal(page,box)
        self.win.canvas.update()


class Studio(Workflow,Trust):
    def advanced_search(self):
        from advanced_search import AdvancedSearch
        if self.doc and not self.canvas.finish_text():
            return
        dialog = AdvancedSearch(self, self.find.query.text() or self.search_box.text())
        try:
            if dialog.exec():
                number, box = dialog.target
                if dialog.target_path is not None and not self.open_path(dialog.target_path):
                    return
                if not self.doc or number >= len(self.doc.pdf):
                    self.notice("The page changed. Search again.")
                    return
                self.find.dismiss()
                self.go(number)
                if box is not None:
                    self.canvas.reveal(number, box)
        finally:
            dialog.release()
            dialog.deleteLater()

    def show_find(self):
        self.find.show_replace(False)
        self.find.show()
        self.find.query.setFocus()
        self.find.query.selectAll()

    def organize(self):
        dialog = Organizer(self)
        try:
            if dialog.exec():
                order = dialog.order()
                if order!=list(range(len(self.doc.pdf))) or any(dialog.angles.values()):
                    self.change(lambda:rearrange(self.doc,order,dialog.angles),True)
        finally:
            dialog.queue.stop()
            dialog.deleteLater()

    def recognize_text(self):
        dlg = Sheet(self,"Recognize text","Read scanned pages and photos alongside existing text. Double-click recognized words to edit them. Check the results for mistakes.")
        language = dlg.choice("Language",["English + Hindi","English","Hindi"])
        dlg.pages()
        review = QCheckBox("Review uncertain words (reads each scan twice)")
        dlg.form.addRow(review)
        dlg.finish("Recognize")
        if not dlg.exec():
            dlg.deleteLater()
            return
        compare = review.isChecked()
        lang = ["hin+eng","eng","hin"][language.currentIndex()]
        pages = dlg.selection
        dlg.deleteLater()
        jobs, mixed = [], []
        for i in pages:
            page = self.doc.pdf[i]
            try:
                if not page.get_text().strip():
                    jobs.append((i,*reading.picture(page)))
                else:
                    regions = reading.photo_regions(page)
                    if regions:
                        mixed.append((i,*reading.mixed_picture(page,regions)))
            except ValueError:
                continue
        if not jobs and not mixed:
            self.error("No unread photos or scanned pages found. Double-click existing words to edit them.")
            return
        layers = self.read_words([(i,data,dpi) for i,data,area,dpi in jobs],lang,upright=True) if jobs else {}
        if mixed and layers is not None:
            # Never turn a page that already has typed text to suit one photo.
            extra = self.read_words([(i,data,dpi) for i,data,area,dpi in mixed],lang)
            if extra is None:
                layers = None
            else:
                layers.update(extra)
                order = {page: n for n, page in enumerate(pages)}
                jobs = sorted(jobs+mixed, key=lambda job: order[job[0]])
        if layers is None:
            self.notice("Reading was cancelled. Nothing changed.")
            return
        flags = []
        if compare:
            try:
                checks = [(i, *ocr_review.smaller(data, dpi, layers[i])) for i,data,area,dpi in jobs]
                alternate = self.read_words(checks, lang)
                if alternate is None:
                    self.notice("Review cancelled. Nothing changed.")
                    return
                for i,data,area,dpi in jobs:
                    with pdf.open("pdf", layers[i]) as first:
                        if reading.turn_of(first) in (90,270):
                            area = pdf.Rect(0,0,area.height,area.width)
                    flags.extend((i,*diff) for diff in ocr_review.differences(layers[i],alternate[i],area))
            except Exception as exc:
                self.error(exc)
                return
        completed,turned = [],[]
        def run():
            for i,data,area,dpi in jobs:
                before = self.doc.pdf[i].rotation
                if reading.place(self.doc.pdf[i],layers[i],area):
                    completed.append(i)
                if self.doc.pdf[i].rotation!=before:
                    turned.append(i)
            if not completed:
                raise ValueError("No new text found. Try another language or choose an image-only page.")
            self.doc.index = completed[0]
        if self.change(run,True):
            upright = f" {len(turned)} page(s) lying on their side were turned upright." if turned else ""
            self.select("Edit")
            self.notice(f"Recognized text on {len(completed)} page(s).{upright} Click a line to edit it or use Ctrl+F to search.")
            if flags:
                start_page = self.doc.index
                dialog = ocr_review.Review(self, flags)
                try:
                    if not dialog.exec():
                        self.go(start_page)
                finally:
                    self.canvas.review_word = None
                    self.canvas.update()
                    dialog.deleteLater()
                self.notice("The first reading was kept. Use Edit text to correct a word or Ctrl+F to search.")
            elif compare:
                self.notice("No differences found. Click a line to edit it. Both readings can still miss text.")

    def number_pages(self):
        dlg = Sheet(self,"Page numbers","Choose pages using numbers or ranges, such as 1, 3-5.")
        fmt = dlg.choice("Format",["Page 1 of 12","1 / 12","1","Page 1"])
        first = dlg.number("Start at",1,0,999999)
        position = dlg.choice("Position",["Bottom center","Bottom right","Bottom left","Top center","Top right","Top left"])
        size = dlg.number("Size",10,5,200," pt")
        color = Swatch(INK)
        dlg.form.addRow("Color",color)
        opacity = dlg.number("Opacity",100,5,100," %")
        dlg.pages()
        dlg.finish()
        def apply():
            for offset,i in enumerate(dlg.selection):
                n,total = first.value()+offset,first.value()+len(dlg.selection)-1
                value = [f"Page {n} of {total}",f"{n} / {total}",str(n),f"Page {n}"][fmt.currentIndex()]
                page_label(self.doc.pdf[i],value,position.currentText(),size.value(),rgb(color.color),opacity.value()/100)
        while dlg.exec():
            if self.change(apply,True):
                break
        dlg.deleteLater()

    def header_footer(self):
        from headers import run
        if self.doc and self.canvas.finish_text():
            run(self)

    def watermark(self):
        from watermark import run
        if self.doc and self.canvas.finish_text():
            run(self)

    def hide_private(self):
        from private import run
        if self.doc:
            run(self)

    def scan_photos(self,paths=None):
        """Make clean pages from photos, with or without an open PDF."""
        from scan_dialog import PHOTOS,ScanDialog
        if self.doc and not self.canvas.finish_text():
            return
        paths = paths or QFileDialog.getOpenFileNames(self,"Choose photos of paper","",PHOTOS)[0]
        if not paths:
            return
        dialog = ScanDialog(self,paths,self.path.name if self.doc else "")
        try:
            made = dialog.result_doc if dialog.exec() else None
            add = dialog.add
        finally:
            dialog.deleteLater()
        if made is None:
            return
        count = len(made)
        if add:
            def insert():
                self.doc.index += 1
                self.doc.pdf.insert_pdf(made,start_at=self.doc.index)
            if self.change(insert,True):
                self.notice(f"{count} {'page' if count==1 else 'pages'} added after page {self.doc.index}. Press Ctrl+Z to undo.")
            made.close()
        else:
            self.start(made,self.free_name("Scan"),True)
            self.notice("To search or copy the words, use Document > Recognize text.")

    def compress_pdf(self):
        dlg = Sheet(self,"Compress PDF","Saves a smaller copy. Your open PDF does not change. If a website asks for a file under a certain size, choose Under a size limit.")
        quality = dlg.choice("Make it",["Balanced · pictures at 150 dpi","High quality · 220 dpi","Small · 96 dpi","Under a size limit"])
        limit = QComboBox()
        limit.setEditable(True)
        limit.addItems(["100 KB","200 KB","300 KB","500 KB","1 MB","2 MB","5 MB","10 MB"])
        limit.setCurrentIndex(1)
        limit.setToolTip("Choose a size, or type one such as 150 KB or 1.5 MB")
        dlg.form.addRow("Largest size",limit)
        def show():
            dlg.form.setRowVisible(limit,quality.currentIndex()==3)
        quality.currentIndexChanged.connect(show)
        show()
        dlg.finish("Save copy")
        chosen = dlg.exec()
        if chosen and quality.currentIndex()==3:
            self.compress_to_limit(limit.currentText())
        elif chosen:
            dpi,jpeg = [(150,77),(220,88),(96,60)][quality.currentIndex()]
            path = self.destination(self.path.with_name(self.path.stem+" - compressed.pdf"))
            if path:
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    compress(self.doc,path,dpi,jpeg)
                    self.notice(f"Saved compressed copy  ·  {Path(path).stat().st_size/1048576:.2f} MB")
                except Exception as exc:
                    self.error(exc)
                finally:
                    QApplication.restoreOverrideCursor()
        dlg.deleteLater()

    def compress_to_limit(self,text):
        from operations import STEPS,compress_to
        from document import write_copy
        found = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(kb|k|mb|m)?\s*",text,re.I)
        wanted = found and float(found[1].replace(",","."))*(1000000 if (found[2] or "k").casefold().startswith("m") else 1000)
        if not wanted or wanted<5000:
            self.error("Type a size such as 200 KB or 1.5 MB.")
            return
        path = self.destination(self.path.with_name(self.path.stem+" - compressed.pdf"))
        if not path:
            return
        if any(session.path and Path(session.path).resolve()==Path(path).resolve() for session in self.sessions):
            self.error("That PDF is open here. Choose another name for the smaller copy.")
            return
        progress = QProgressDialog("Looking for the best quality that fits…","Cancel",0,0,self)
        progress.setWindowTitle("Compress PDF")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)
        def tick():
            QApplication.processEvents()
            if progress.wasCanceled():
                raise InterruptedError
        said = lambda size:f"{size/1000000:.2f} MB" if size>=1000000 else f"{ceil(size/1000)} KB"
        try:
            result,size,step = compress_to(self.doc,wanted,tick)
        except InterruptedError:
            self.notice("Compressing canceled. Nothing was saved.")
            return
        except Exception as exc:
            self.error(exc)
            return
        finally:
            progress.close()
            progress.deleteLater()
        with result:
            if size>wanted:
                yes = QMessageBox.StandardButton
                if QMessageBox.question(self,"Compress PDF",f"The smallest this PDF can get is {said(size)}, which is over {said(wanted)}. "
                        "Fewer pages would make it smaller: use Pages > Split or Extract.\n\nSave the smallest copy anyway?",yes.Yes|yes.No,yes.No)!=yes.Yes:
                    self.notice("Nothing was saved.")
                    return
            try:
                write_copy(result,path,self.doc.password,use_objstms=1)
            except Exception as exc:
                self.error(exc)
                return
        self.notice(f"Saved {Path(path).name}  ·  {said(Path(path).stat().st_size)}"
                    +("  ·  Pictures are less sharp now, so check that they can still be read" if STEPS[step] and STEPS[step][0]<90 else ""))

    def archive_copy(self):
        if not self.doc or not self.canvas.finish_text():
            return
        dlg = Sheet(self,"Archive copy (PDF/A)","Saves a separate copy for long-term storage, as offices, courts and archives often ask for. "
            "Fonts and colors are stored inside the file, so it looks the same on any computer, now and years later.\n\n"
            "In the copy, form answers, comments and stamps become a fixed part of the page. It has no password, attachments or digital signature. Your open PDF does not change.")
        dlg.finish("Save copy")
        chosen = dlg.exec()
        dlg.deleteLater()
        path = chosen and self.destination(self.path.with_name(self.path.stem+" - archive.pdf"))
        if not path:
            return
        if any(session.path and Path(session.path).resolve()==Path(path).resolve() for session in self.sessions):
            self.error("That PDF is open here. Choose another name for the archive copy.")
            return
        import archive
        progress = QProgressDialog("Making the archive copy…","Cancel",0,len(self.doc.pdf),self)
        progress.setWindowTitle("Archive copy")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)
        def tick(done,total):
            progress.setValue(min(done,total-1))
            QApplication.processEvents()
            if progress.wasCanceled():
                raise InterruptedError
        try:
            pictures = archive.make(self.doc.pdf,path,self.path.stem,tick=tick)
        except InterruptedError:
            self.notice("Archive copy canceled. Nothing was saved.")
            return
        except Exception as exc:
            self.error(exc)
            return
        finally:
            progress.close()
            progress.deleteLater()
        self.notice(f"Archive copy saved as {Path(path).name}")
        if pictures:
            shown = ", ".join(str(n+1) for n in pictures[:12])+("…" if len(pictures)>12 else "")
            QMessageBox.information(self,"Archive copy",f"The copy is saved.\n\n{'Page' if len(pictures)==1 else 'Pages'} {shown} "
                f"contained something PDF/A can’t store exactly, so {'it was' if len(pictures)==1 else 'they were'} saved as "
                f"{'a sharp picture' if len(pictures)==1 else 'sharp pictures'}. Most words there can still be searched.")

    def properties(self):
        dlg = Sheet(self,"Document properties")
        values = self.doc.pdf.metadata
        fields = {}
        for name in ("title","author","subject","keywords"):
            fields[name] = QLineEdit(values.get(name) or "")
            dlg.form.addRow(name.title(),fields[name])
        dlg.form.addRow("Format",label(values["format"]))
        dlg.form.addRow("Pages",label(str(len(self.doc.pdf))))
        dlg.finish()
        if dlg.exec():
            values.update({name:item.text() for name,item in fields.items()})
            self.change(lambda:self.doc.pdf.set_metadata(values))
        dlg.deleteLater()

    def print_pdf(self):
        from printing import PrintDialog
        if not self.doc or not self.canvas.finish_text():
            return
        dialog = PrintDialog(self)
        done = dialog.exec()
        system,saved = dialog.system,dialog.printer.currentData() is None
        dialog.deleteLater()
        if done and system:
            self.print_system()
        elif done:
            self.notice("Saved the print file." if saved else "Sent to the printer.")

    def print_system(self):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(self.path.name)
        dlg = QPrintDialog(printer,self)
        dlg.setMinMax(1,len(self.doc.pdf))
        dlg.setFromTo(1,len(self.doc.pdf))
        dlg.setOption(QAbstractPrintDialog.PrintDialogOption.PrintPageRange,True)
        dlg.setOption(QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage,True)
        if not dlg.exec():
            return
        indices = list(range(len(self.doc.pdf)))
        if printer.printRange()==QPrinter.PrintRange.PageRange:
            indices = indices[printer.fromPage()-1:printer.toPage()]
        elif printer.printRange()==QPrinter.PrintRange.CurrentPage:
            indices = [self.doc.index]
        if printer.pageOrder()==QPrinter.PageOrder.LastPageFirst:
            indices.reverse()
        painter = QPainter()
        try:
            if not painter.begin(printer):
                raise RuntimeError("The printer could not start the print job.")
            for n,i in enumerate(indices):
                if n and not printer.newPage():
                    raise RuntimeError("The printer could not start a new page.")
                page = self.doc.pdf[i]
                scale = min(300/72,sqrt(16_000_000/page.rect.get_area()))
                pix = page.get_pixmap(matrix=pdf.Matrix(scale,scale))
                image = QImage(pix.samples_mv,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888)
                box = QRectF(painter.viewport())
                factor = min(box.width()/pix.width,box.height()/pix.height)
                target = QRectF(0,0,pix.width*factor,pix.height*factor)
                target.moveCenter(box.center())
                painter.drawImage(target,image)
        except Exception as exc:
            printer.abort()
            self.error(exc)
        finally:
            if painter.isActive():
                painter.end()
            dlg.deleteLater()


    def fill_fields(self):
        page = self.doc.page
        dlg = Sheet(self,f"Fill form  ·  Page {self.doc.index+1}",
                    "Update the editable fields on this page.",510)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        fields = QWidget()
        form = QFormLayout(fields)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        controls = []
        for field in page.widgets():
            if field.field_flags & pdf.PDF_FIELD_IS_READ_ONLY:
                continue
            value = field.field_value or ""
            if field.field_type==pdf.PDF_WIDGET_TYPE_TEXT:
                if field.field_flags & pdf.PDF_TX_FIELD_IS_PASSWORD:
                    continue
                if field.field_flags & pdf.PDF_TX_FIELD_IS_MULTILINE:
                    edit = QPlainTextEdit(value)
                    edit.setMaximumHeight(86)
                    read = edit.toPlainText
                else:
                    edit = QLineEdit(value)
                    if field.text_maxlen:
                        edit.setMaxLength(field.text_maxlen)
                    read = edit.text
            elif field.field_type==pdf.PDF_WIDGET_TYPE_CHECKBOX:
                edit = QCheckBox()
                on = field.on_state() or "Yes"
                edit.setChecked(value not in ("","Off",False))
                read = lambda box=edit,state=on:state if box.isChecked() else "Off"
            elif field.field_type==pdf.PDF_WIDGET_TYPE_COMBOBOX:
                edit = QComboBox()
                edit.addItems([str(x) for x in field.choice_values or []])
                edit.setCurrentIndex(edit.findText(str(value)))
                read = edit.currentText
            else:
                continue
            form.addRow(label(field.field_label or field.field_name or "Field",13),edit)
            controls.append((field.xref,read,read()))
        if not controls:
            dlg.deleteLater()
            self.notice("No editable text fields, checkboxes or drop-downs on this page. Use Text to type on a flat form.")
            return
        scroll.setWidget(fields)
        scroll.setMinimumHeight(min(335,len(controls)*56+25))
        dlg.col.addWidget(scroll)
        dlg.finish()
        def update():
            for xref,read,old in controls:
                if old!=read():
                    field = page.load_widget(xref)
                    field.field_value = read()
                    field.update()
        if dlg.exec() and any(old!=read() for _,read,old in controls):
            self.change(update,True)
        dlg.deleteLater()

    def bookmarks(self):
        from bookmark_tools import BookmarkDialog
        dialog=BookmarkDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def annotate(self,point):
        page = self.doc.page
        pos = pdf.Point(point.x(),point.y()) * page.derotation_matrix
        existing = next((a for a in page.annots(types=[pdf.PDF_ANNOT_TEXT]) if a.rect.contains(pos)),None)
        before = existing.info.get("content","") if existing else ""
        text,ok = QInputDialog.getMultiLineText(self,"Comment","Note on this page",before)
        if not ok or text==before:
            return
        if existing:
            def update():
                if text.strip():
                    existing.set_info(content=text)
                    existing.update()
                else:
                    page.delete_annot(existing)
            self.change(update)
        elif text.strip():
            self.change(lambda:page.add_text_annot(pos,text))
            self.select("Hand")

    def extra_area(self, mode, box, color, width):
        from operations import page_area
        if mode in ("Text field","Checkbox","Drop-down"):
            self.create_form_field(mode,box)
            return
        if mode=="Snapshot":
            self.copy_area(box)
            return
        if mode=="Redact":
            buttons = QMessageBox.StandardButton
            if QMessageBox.question(self,"Redact area",
                "Remove intersecting text, graphics and image pixels? Review the result before sharing. "
                "Comments touching the area are removed. Check form answers, attached files (Files, in the left panel) and file details separately.",
                buttons.Yes|buttons.No,buttons.No)!=buttons.Yes:
                return
        def apply():
            index = self.doc.index
            if mode=="Redact":
                # Marks and comments in the area must go too, not just the page under them.
                for xref,area,meta,_ in objects.listing(self.doc.pdf,self.doc.pdf[index]):
                    if area.intersects(box) and not meta:
                        objects.remove(self.doc.pdf,self.doc.pdf[index],xref)
                objects.flatten(self.doc.pdf,index)
            page_area(self.doc.pdf[index],mode,box,color,width)
        if self.change(apply,mode=="Crop"):
            if mode in ("Redact","Crop"):
                self.select("Hand")
                if mode=="Redact":
                    self.notice("Content removed. An unredacted original may remain in Data\\Backups after you save.")


    def read_aloud(self):
        if self.read_bar.reading:
            self.read_bar.stop()
        else:
            self.read_bar.begin()

    def copy_area(self, box, *, save=False):
        """Render the same PNG for a clipboard copy or a file."""
        page = self.doc.page
        area = pdf.Rect(box) & page.rect
        if area.is_empty or min(area.width,area.height) < 4:
            self.notice(TOOLS["Snapshot"][1])
            return
        dpi = min(200, int(72*sqrt(24_000_000/(area.width*area.height))))
        if save:
            name = self.path.with_name(f"{self.path.stem} - page {self.doc.index+1} snapshot.png")
            chosen = QFileDialog.getSaveFileName(self, "Save snapshot as picture", str(name), "PNG picture (*.png)")[0]
            if not chosen:
                self.notice("Snapshot cancelled.")
                return
            target = Path(chosen)
            if not target.suffix:
                target = target.with_suffix(".png")
                if target.exists() and QMessageBox.question(self, "Replace picture?", f"Replace {target.name}?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return
            if target.suffix.lower() != ".png":
                self.notice("Choose a name ending in .png to save the snapshot.")
                return
        try:
            pix = page.get_pixmap(dpi=max(1,dpi), clip=area, alpha=False, colorspace=pdf.csRGB)
            png = pix.tobytes("png")
            if save:
                output = QSaveFile(str(target))
                if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(png) != len(png) or not output.commit():
                    raise OSError(output.errorString())
                self.notice(f"Saved {target.name} ({pix.width} × {pix.height} pixels).")
                return
        except Exception as exc:
            self.error(exc)
            return
        image = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        image.setDotsPerMeterX(round(dpi/0.0254))
        image.setDotsPerMeterY(round(dpi/0.0254))
        content = QMimeData()
        content.setImageData(image)
        content.setData("image/png", png)
        QApplication.clipboard().setMimeData(content)
        self.notice(f"Copied a picture of that part ({pix.width} × {pix.height} pixels). Paste with Ctrl+V. Shift-drag to save a PNG.")

    def flatten_form_copy(self):
        from operations import flatten_forms
        widgets=[field for page in self.doc.pdf for field in page.widgets()]
        if not widgets:
            self.notice("No fillable form fields found in this document.")
            return
        text="Save a separate copy with field values fixed into the pages. You can continue editing the working document."
        if any(field.field_type==pdf.PDF_WIDGET_TYPE_SIGNATURE and field.is_signed for field in widgets):
            text+=" Existing digital signatures will be invalidated in the completed copy."
        dlg=Sheet(self,"Completed form copy",text)
        dlg.finish("Choose filename")
        accepted=dlg.exec()
        dlg.deleteLater()
        if not accepted:
            return
        path=self.destination(self.path.with_name(self.path.stem+" - completed.pdf"))
        if not path:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            flatten_forms(self.doc,path)
            self.notice("Saved completed form copy  ·  "+str(path))
        except Exception as exc:
            self.error(exc)
        finally:
            QApplication.restoreOverrideCursor()

    def edit_form_properties(self,xref):
        from PySide6.QtWidgets import QDoubleSpinBox
        from operations import change_field
        page = self.doc.page
        field = page.load_widget(xref)
        if not field or field.field_type not in (pdf.PDF_WIDGET_TYPE_TEXT,
            pdf.PDF_WIDGET_TYPE_CHECKBOX,pdf.PDF_WIDGET_TYPE_COMBOBOX):
            self.notice("Choose a text field, checkbox or drop-down.")
            return
        dlg = Sheet(self,"Field properties","Changes use standard PDF form fonts. Review the field appearance after editing.")
        dlg.form.addRow("Field name",label(field.field_name,14,INK,600))
        caption = QLineEdit(field.field_label or field.field_name)
        dlg.form.addRow("Label",caption)
        font = dlg.choice("Font",["Helvetica","Courier","Times"])
        faces = ["Helv","Cour","TiRo"]
        current = (field.text_font or "Helv").casefold()
        font.setCurrentIndex(next((i for i,face in enumerate(faces) if face.casefold()==current),0))
        box = field.rect*page.rotation_matrix
        controls = []
        for title,value in [("Left",box.x0),("Top",box.y0),("Width",box.width),("Height",box.height)]:
            control = QDoubleSpinBox()
            control.setRange(-100000,100000)
            control.setDecimals(3)
            control.setSuffix(" pt")
            control.setValue(value)
            dlg.form.addRow(title,control)
            controls.append(control)
        size = QDoubleSpinBox()
        size.setRange(0,500)
        size.setDecimals(3)
        size.setSuffix(" pt")
        size.setValue(field.text_fontsize)
        dlg.form.addRow("Text size",size)
        size.setSpecialValueText("Automatic")
        required = QCheckBox("Required")
        required.setChecked(bool(field.field_flags & pdf.PDF_FIELD_IS_REQUIRED))
        dlg.form.addRow("",required)
        dlg.finish()
        def drop():
            dlg.done(2)
        dlg.col.itemAt(dlg.col.count()-1).layout().insertWidget(0,button("Delete field","Trash2",drop))
        while answer := dlg.exec():
            if answer==2:
                index = self.doc.index
                def remove():
                    page = self.doc.pdf[index]
                    page.delete_widget(page.load_widget(xref))
                if self.change(remove):
                    self.notice("Field deleted. Press Ctrl+Z to undo.")
                break
            x,y,width,height = [control.value() for control in controls]
            if width<=0 or height<=0:
                QMessageBox.warning(dlg,"Field properties","Use a positive width and height.")
                continue
            rect = pdf.Rect(x,y,x+width,y+height)
            if self.change(lambda:change_field(self.doc.page,xref,rect,caption.text(),field.text_fontsize if abs(size.value()-field.text_fontsize)<.001 else size.value(),required.isChecked(),faces[font.currentIndex()])):
                break
        dlg.deleteLater()

    def show_export_result(self,result):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        dlg = Sheet(self,"Export complete","Your files are ready.",560)
        location = QLineEdit(str(result))
        location.setReadOnly(True)
        location.setAccessibleName("Export folder")
        location.setToolTip(str(result))
        location.setMinimumHeight(37)
        dlg.col.addWidget(location)
        actions = hbox(gap=9)
        actions.addStretch()
        actions.addWidget(button("Close",None,dlg.reject))
        actions.addWidget(button("Open folder","FolderOpen",dlg.accept,style="primary"))
        dlg.col.addLayout(actions)
        try:
            if dlg.exec():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(result)))
        finally:
            dlg.deleteLater()

    def review_comments(self):
        from review import ReviewDialog
        dialog = ReviewDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def over_pages(self,title,pages,work):
        """Run slow work on several pages, with a way to stop it. The work gets a function to call before each page."""
        progress = QProgressDialog(title,"Cancel",0,len(pages),self)
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setWindowTitle("MH PDF Editor")
        progress.setMinimumDuration(700)
        progress.setAutoReset(False)
        def tick(done,index):
            progress.setLabelText(f"{title}  Page {index+1}, {done+1} of {len(pages)}")
            progress.setValue(done)
            QApplication.processEvents()
            return not progress.wasCanceled()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.doc.change(lambda:work(tick))
            return True
        except Exception as exc:
            failure = exc
        finally:
            QApplication.restoreOverrideCursor()
            progress.close()
            progress.deleteLater()
        self.sync(True,stay=True)
        self.error(failure)
        return False

    def choose_pages(self,title,text,action):
        if len(self.doc.pdf)==1:
            return [0]
        dlg = Sheet(self,title,text)
        dlg.pages()
        dlg.finish(action)
        done,pages = dlg.exec(),getattr(dlg,"selection",[])
        dlg.deleteLater()
        return pages if done else None

    def find_fields(self):
        """Make a printed form fillable."""
        import autoform
        pages = self.choose_pages("Find fields","Finds blank lines, boxes and empty table cells, and makes them fillable. Works on scans too. "
                                  "Fields that are already there stay as they are.","Find fields")
        if not pages or not self.canvas.finish_text():
            return
        result = []
        def run(tick):
            result[:] = autoform.add(self.doc.pdf,pages,tick)
            if not result[0]:
                raise ValueError("No places to fill in were found. If the page is sideways, rotate it first. You can also draw the fields yourself "
                                 "with Text field and Checkbox, or write on the page with Add text and Tick.")
            self.doc.index = next((i for i in pages if next(self.doc.pdf[i].widgets(),None)),self.doc.index)
        if not self.over_pages("Finding places to fill in…",pages,run):
            return
        self.select("Hand")
        self.sync(True)
        count,touched,straight = result
        self.notice(f"Made {count} field{'s' if count!=1 else ''}"+(f" on {touched} pages" if touched>1 else "")+
                    (" and straightened the scan" if straight else "")+". Click one and type. Tab goes to the next.")

    def straighten(self):
        """Turn crooked scans upright."""
        import scanlines
        pages = self.choose_pages("Straighten scans","Turns crooked scanned pages upright. The picture itself is not saved again, so it stays as sharp as it was.","Straighten")
        if not pages or not self.canvas.finish_text():
            return
        done,marked = [],[]
        def run(tick):
            for n,i in enumerate(pages):
                if not tick(n,i):
                    raise ValueError("Stopped. Nothing was changed.")
                page = self.doc.pdf[i]
                if not scanlines.is_scan(page):
                    continue
                angle = scanlines.lean(page)
                if abs(angle)>.15 and objects.annotation_refs(self.doc.pdf,page):
                    marked.append(i)
                elif scanlines.straighten(page,angle):
                    done.append(i)
            if not done:
                raise ValueError("The crooked page has added items, links or fields that would no longer fit. Straighten a scan before you add things to it." if marked else
                                 "No crooked scans were found. This tool is for scanned pages that lean by up to 8 degrees.")
            self.doc.index = done[0]
        if self.over_pages("Straightening…",pages,run):
            self.sync(True)
            self.notice(f"Straightened {len(done)} page{'s' if len(done)!=1 else ''}."+(f" Left {len(marked)} as it was, because of added items." if marked else ""))

    def qr_code(self):
        from codes import run
        if self.doc and self.canvas.finish_text():
            run(self)

    def fill_from_list(self):
        from fill_list import run
        if self.doc:
            run(self)

    def page_size(self):
        """Put pages on A4 or another paper."""
        import papersize
        used = papersize.summary(self.doc.pdf)
        told = ", ".join(f"{count} × {title}" for title,count in used[:4])+(" and more" if len(used)>4 else "")
        dlg = Sheet(self,"Page size","Now: "+told+". Text and pictures keep their quality.")
        page = self.doc.page.rect
        paper = dlg.choice("Paper",[*papersize.PAPERS,"Same as this page","Other"])
        wide,high = dlg.number("Width",210,30,3000," mm"),dlg.number("Height",297,30,3000," mm")
        direction = dlg.choice("Direction",["Keep for each page","Portrait","Landscape"])
        grow = dlg.choice("Content",["Fit to the paper","Keep its size"])
        margin = dlg.number("White edge",0,0,100," mm")
        dlg.pages()
        dlg.finish("Change size")
        def arrange(*_):
            for box in (wide,high):
                dlg.form.setRowVisible(box,paper.currentText()=="Other")
            dlg.form.setRowVisible(margin,grow.currentIndex()==0)
            dlg.adjustSize()
        paper.currentIndexChanged.connect(arrange)
        grow.currentIndexChanged.connect(arrange)
        arrange()
        done = dlg.exec()
        name,mm = paper.currentText(),papersize.MM
        size = (page.width,page.height) if name=="Same as this page" else (wide.value()*mm,high.value()*mm) if name=="Other" else tuple(v*mm for v in papersize.PAPERS[name])
        if name=="Other" and direction.currentIndex()==0 and len(self.doc.pdf)==1:
            way = "landscape" if size[0]>size[1] else "portrait"
        else:
            way = ("keep","portrait","landscape")[direction.currentIndex()]
        fit,edge,pages = grow.currentIndex()==0,margin.value()*mm if grow.currentIndex()==0 else 0,getattr(dlg,"selection",[])
        dlg.deleteLater()
        if not done or not self.canvas.finish_text():
            return
        count = []
        def run(tick):
            count[:] = [papersize.fit(self.doc.pdf,pages,size,way,fit,edge,tick)]
            if not count[0]:
                raise ValueError("These pages already have this size.")
        if self.over_pages("Changing the page size…",pages,run):
            self.sync(True)
            self.notice(f"Changed the size of {count[0]} page{'s' if count[0]!=1 else ''}. Press Ctrl+Z to undo.")

    def create_form_field(self,kind,box):
        from operations import create_field
        dlg = Sheet(self,"Create "+kind.lower(),"Each field needs a unique name. Fill it using Forms > Fill form.")
        used = {field.field_name for page in self.doc.pdf for field in page.widgets()}
        index = 1
        while f"Field {index}" in used:
            index += 1
        name = QLineEdit(f"Field {index}")
        caption = QLineEdit()
        caption.setPlaceholderText("Optional label for the Fill form dialog")
        dlg.form.addRow("Field name",name)
        dlg.form.addRow("Label",caption)
        required = QCheckBox("Required")
        dlg.form.addRow("",required)
        multiline = QCheckBox("Allow multiple lines")
        if kind=="Text field":
            dlg.form.addRow("",multiline)
        size = dlg.number("Text size",11,0,200," pt")
        size.setSpecialValueText("Automatic")
        if kind=="Checkbox":
            size.hide()
            dlg.form.labelForField(size).hide()
        choices = QPlainTextEdit()
        if kind=="Drop-down":
            choices.setPlaceholderText("One choice per line")
            choices.setPlainText("Choose an option\nApproved\nPending")
            choices.setMaximumHeight(130)
            dlg.form.addRow("Choices",choices)
        dlg.finish("Create field")
        while dlg.exec():
            if self.change(lambda:create_field(self.doc.page,box,kind,name.text(),caption.text(),
                                               required.isChecked(),multiline.isChecked(),choices.toPlainText().splitlines(),size.value())):
                break
        dlg.deleteLater()

    def ribbon(self):
        frame = QWidget()
        frame.setObjectName("bar")
        col = vbox(frame)
        actions = {
            "Flatten copy":("FileCheck2",self.flatten_form_copy),
            "Table":("Grid2x2",lambda:self.table()),
            "Fix marks":("CheckCheck",self.fix_marks),
            "Excel tables":("Grid2x2",lambda:self.export(False,"xlsx")),
            "Comments":("MessageSquareText",self.review_comments),
            "Fill form":("Form",self.fill_fields), "Fill from a list":("Rows3",self.fill_from_list), "QR code":("QrCode",self.qr_code), "Find fields":("ListChecks",self.find_fields), "Organize":("Grid2x2",self.organize),
            "Insert":("FilePlus2",self.add_menu),"Scan photos":("ScanLine",self.scan_photos), "Extract":("FileOutput",self.extract),
            "Split":("Scissors",lambda:self.export(True)), "Rotate":("RotateCw",self.rotate), "Straighten":("Straighten",self.straighten), "Page size":("Maximize",self.page_size),
            "Header and footer":("PanelTopBottom",self.header_footer),
            "Number pages":("ListOrdered",self.number_pages),
            "Watermark":("Droplets",self.watermark), "Private details":("ScanEye",self.hide_private), "Bookmarks":("BookMarked",self.bookmarks),
            "Recognize text":("ScanText",self.recognize_text),"Compress":("Shrink",self.compress_pdf),"Archive copy":("FileArchive",self.archive_copy),
            "Properties":("Info",self.properties),"Protect PDF":("LockKeyhole",self.protect),"Remove password":("ShieldOff",self.unlock),
            "Convert":("FileOutput",self.export),"Many files":("Files",self.many_files),
            "Certificate":("ShieldCheck",self.sign_certificate),"Verify signatures":("FileSearch",self.check_signatures),
            "Compare":("BookOpen",self.compare_files),
            "Delete page":("Trash2",self.delete_page),"Find and replace":("TextSearch",self.show_find),
            "Fit page":("Maximize",lambda:self.fit_to("page")),"Fit width":("Maximize2",lambda:self.fit_to("width")),
            "Actual size":("ZoomIn",lambda:self.zoom(1,True)),"Page panel":("PanelLeft",self.toggle_side),
            "From files":("FilePlus",self.convert),"Combine":("Files",self.merge),
            "Attach file":("Paperclip",self.attach_file),
            "Read aloud":("Volume2",self.read_aloud),
            "Two pages":("Columns2",self.two_pages),
            "Book view":("BookOpen",lambda:self.two_pages(cover=True)),
        }
        tips = {"Scan photos":"Turn phone photos of paper or cards into straight, clean pages",
                "Archive copy":"Save a PDF/A copy for long-term storage",
                "Header and footer":"Put text, page numbers, the date or the file name at the top or bottom of pages",
                "Certificate":"Sign with a certificate, so readers can see who signed and whether the file changed",
                "Verify signatures":"See who signed this PDF and whether it changed afterwards",
                "Compare":"Show what changed between two versions of a file",
                "Fix marks":"Make added text, pictures and shapes a permanent part of the pages",
                "Private details":"Find phone numbers, e-mail addresses and ID numbers, and remove them for good",
                "Watermark":"Put words or a logo across the pages, and change or remove them later",
                "QR code":"Make a QR code or barcode, or read the ones on this page",
                "Fill from a list":"Fill this form for every row of an Excel or CSV list",
                "Page size":"Put pages on A4 or another paper size",
                "Split":"Make separate PDFs by number of pages, bookmarks or file size",
                "Straighten":"Turn crooked scans upright",
                "Find fields":"Find the blank lines, boxes and empty cells of a printed form and make them fillable",
                "Fill form":"Fill the fields on this page in a list. You can also click a field on the page.",
                "Flatten copy":"Save a copy with form answers fixed into the pages",
                "Recognize text":"Make scanned pages searchable (OCR)",
                "Convert":"Save this PDF as Word, Excel, PowerPoint, pictures or text",
                "From files":"Turn Word, Excel, photos and other files into a PDF",
                "Combine":"Join PDFs and other files into one",
                "Delete page":"Delete this page  (Delete)", "Find and replace":"Find text, and replace it  (Ctrl+F)",
                "Fit page":"Show the whole page  (Ctrl+0)", "Fit width":"Fill the width with the page",
                "Actual size":"Show the page at 100%  (Ctrl+1)", "Page panel":"Show or hide the page list",
                "Two pages":"Pair pages 1 and 2, then 3 and 4. Click again for one at a time",
                "Book view":"Show the cover alone on the right, then pair pages 2 and 3. Click again for one at a time",
                "Read aloud":"Start at the first selected word or the top of this page and keep reading",
                "Attach file":"Put a file inside this PDF, such as an invoice, a photo or a spreadsheet",
                "Insert":"Insert a blank page, pages from files or photos, or extract pages"}
        from frame import RIBBON, Ribbon, RIBBON_STYLE
        self.ribbon_bar = Ribbon(self,actions,tips)
        self.ribbon_bar.setStyleSheet(theme.sheet(RIBBON_STYLE))
        col.addWidget(self.ribbon_bar)
        self.tabs = self.ribbon_bar.tabs
        # Every tool by tab, for Find a tool. Home only repeats tools from the other tabs.
        self.groups = {}
        for name,groups in RIBBON.items():
            if name!="Home":
                self.groups[name] = list(dict.fromkeys(key for _,large,small in groups for key in large+small))
        self.tools,self.commands = {},{}
        for key,buttons in self.ribbon_bar.made.items():
            (self.tools if key in TOOLS else self.commands)[key] = buttons[0]
        self.find = FindBar(self)
        col.addWidget(self.find)
        from aloud import ReadBar
        self.read_bar = ReadBar(self)
        col.addWidget(self.read_bar)
        from trust import SignatureBar
        self.signature_bar = SignatureBar(self)
        col.addWidget(self.signature_bar)
        return frame

    def tab(self,name):
        from frame import OLD
        name = OLD.get(name,name)
        self.group = name
        self.ribbon_bar.show(name)

    def compact(self):
        compact_brand = bool(self.sessions) and self.width()<1100
        self.brand.setVisible(not compact_brand)
        self.logo.setVisible(compact_brand)
        if hasattr(self,"ribbon_bar"):
            self.ribbon_bar.fit()

    def fix_marks(self):
        if not any(meta for page in self.doc.pdf for _,_,meta,_ in objects.listing(self.doc.pdf,page)):
            self.notice("There is no added text, picture or shape to fix in place.")
            return
        if self.change(lambda:objects.flatten(self.doc.pdf),True):
            self.notice("Added items are now part of the pages. Press Ctrl+Z to undo.")

    def escape_tool(self):
        if self.canvas.editor:
            self.canvas.finish_text()
        elif self.canvas.selected or self.canvas.words:
            self.canvas.choose()
        elif self.find.isVisible():
            self.find.dismiss()
        elif self.isFullScreen():
            self.showNormal()
        else:
            self.select("Hand")

    def messages(self):
        dlg = Sheet(self,"Messages","Recent notifications for this document.")
        listing = QListWidget()
        listing.addItems(list(reversed(self.history)) or ["No notifications yet."])
        listing.setWordWrap(True)
        dlg.col.addWidget(listing)
        dlg.col.addWidget(button("Close",None,dlg.accept,style="outline"))
        dlg.exec()
        dlg.deleteLater()

