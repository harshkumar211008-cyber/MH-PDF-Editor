"""Fill the same form once for every row of an Excel or CSV list."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
import csv
import io
import re
import xml.etree.ElementTree as ET

import pymupdf as pdf
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QHeaderView, QMessageBox, QProgressDialog, QTableWidget, QTableWidgetItem

import papersize
from parts import file_name
from widgets import INK, MUTED, button, hbox, label, vbox

YES = {"yes", "y", "x", "true", "1", "on", "ok", "haan", "हाँ", "हां", "✓", "✔", "☑"}
NO = {"", "no", "n", "false", "0", "off", "nahi", "नहीं", "-"}
TEXT, CHECK, CHOICE = pdf.PDF_WIDGET_TYPE_TEXT, pdf.PDF_WIDGET_TYPE_CHECKBOX, pdf.PDF_WIDGET_TYPE_COMBOBOX
LARGEST = 150_000_000


# Reading the list

def read_table(path):
    """(column titles, rows) with every value as text."""
    path = Path(path)
    kind = path.suffix.casefold()
    if kind in (".xlsx", ".xlsm"):
        rows = read_excel(path)
    elif kind in (".csv", ".txt", ".tsv"):
        rows = read_csv(path)
    else:
        raise ValueError("Choose an Excel file (.xlsx) or a CSV file. Older Excel files can be saved again as .xlsx.")
    rows = [[value.strip() for value in row] for row in rows]
    rows = [row for row in rows if any(row)]
    if len(rows) < 2:
        raise ValueError("The list needs column titles in the first row and at least one row below them.")
    width = max(map(len, rows))
    rows = [row+[""]*(width-len(row)) for row in rows]
    keep = [n for n in range(width) if any(row[n] for row in rows)]
    titles, seen = [], set()
    for n in keep:
        title = " ".join(rows[0][n].split()) or f"Column {n+1}"
        base, number = title, 2
        while title in seen:
            title, number = f"{base} ({number})", number+1
        seen.add(title)
        titles.append(title)
    return titles, [[row[n] for n in keep] for row in rows[1:]]


def read_csv(path):
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", "replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
    first = text.split("\n", 1)[0]
    comma = max(",;\t", key=first.count)
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=comma))


def read_excel(path):
    try:
        with ZipFile(path) as book:
            if sum(item.file_size for item in book.infolist()) > LARGEST:
                raise ValueError("This Excel file is too large for a list.")
            names = set(book.namelist())
            tree = lambda name: ET.fromstring(book.read(name))
            root = tree("xl/workbook.xml")
            links = {r.get("Id"): r.get("Target") for r in tree("xl/_rels/workbook.xml.rels")}
            sheets = [s for s in root.iterfind(".//{*}sheet") if s.get("state", "visible") == "visible"]
            target = next(v for k, v in sheets[0].attrib.items() if k.endswith("}id"))
            place = links[target]
            place = place.lstrip("/") if place.startswith("/") else "xl/"+place
            words = []
            if "xl/sharedStrings.xml" in names:
                words = [letters(item) for item in tree("xl/sharedStrings.xml").iterfind("{*}si")]
            looks = formats(tree("xl/styles.xml")) if "xl/styles.xml" in names else []
            settings = root.find("{*}workbookPr")
            late = settings is not None and settings.get("date1904") in ("1", "true")
            rows = []
            for row in tree(place).iterfind(".//{*}sheetData/{*}row"):
                line = []
                for cell in row.iterfind("{*}c"):
                    at = column(cell.get("r")) if cell.get("r") else len(line)
                    if at > 500:
                        break
                    line += [""]*(at+1-len(line))
                    line[at] = value(cell, words, looks, late)
                rows.append(line)
            return rows
    except (BadZipFile, KeyError, IndexError, StopIteration, ET.ParseError):
        raise ValueError("This Excel file can’t be read. Open it in Excel, save it again as .xlsx, then try again. A file with a password can’t be used.") from None


def letters(item):
    """The text of a cell without the reading aids that some languages add."""
    return "".join(t.text or "" for part in item if part.tag.endswith("}t") or part.tag.endswith("}r")
                   for t in ([part] if part.tag.endswith("}t") else part.iterfind("{*}t")))


def column(place):
    number = 0
    for letter in re.match(r"[A-Z]+", place)[0]:
        number = number*26+ord(letter)-64
    return number-1


def formats(styles):
    """How each cell style shows a number: date, time, both, or a number format."""
    own = {int(f.get("numFmtId")): f.get("formatCode") or "" for f in styles.iterfind(".//{*}numFmts/{*}numFmt")}
    known = {1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%", 22: "d h:m",
             **dict.fromkeys((14, 15, 16, 17), "d"), **dict.fromkeys((18, 19, 20, 21, 45, 46, 47), "h:m")}
    out = []
    for style in styles.iterfind(".//{*}cellXfs/{*}xf"):
        number = int(style.get("numFmtId") or 0)
        code = own.get(number, known.get(number, ""))
        out.append(re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|_.|\*.', "", code).split(";")[0].lower())
    return out


def value(cell, words, looks, late):
    kind, found = cell.get("t", "n"), cell.find("{*}v")
    if kind == "inlineStr":
        inside = cell.find("{*}is")
        return letters(inside) if inside is not None else ""
    text = found.text or "" if found is not None else ""
    if kind == "s":
        return words[int(text)] if text else ""
    if kind == "b":
        return "Yes" if text == "1" else "No"
    if kind == "e":
        return ""
    if kind == "str" or not text:
        return text
    try:
        number = float(text)
    except ValueError:
        return text
    style = int(cell.get("s") or 0)
    look = looks[style] if style < len(looks) else ""
    day, clock = bool(re.search("[dy]", look)), "h" in look
    if (day or clock) and 0 <= number < 2958466:
        moment = datetime(1904, 1, 1) if late else datetime(1899, 12, 30)
        moment += timedelta(seconds=round(number*86400))
        return " ".join(([f"{moment:%d-%m-%Y}"] if day else [])+([f"{moment:%H:%M}"] if clock else []))
    if look.endswith("%"):
        decimals = len(look.split(".")[1])-1 if "." in look else 0
        return f"{number*100:.{decimals}f}%"
    if re.fullmatch(r"0{2,}", look):                        # Codes with leading zeros, such as 007.
        return f"{number:.0f}".zfill(len(look))
    if re.search(r"\.0+$", look):
        return f"{number:.{len(look.split('.')[-1])}f}"
    return f"{number:.0f}" if number == int(number) and abs(number) < 1e15 else f"{number:.15g}"


# The form

def fields(doc):
    """{field name: what is known about it} in reading order, and how many fields can't be filled this way."""
    found, other = {}, set()
    for page in doc:
        for widget in sorted(page.widgets(), key=lambda w: (round((w.rect*page.rotation_matrix).normalize().y0/6), (w.rect*page.rotation_matrix).normalize().x0)):
            if widget.field_type not in (TEXT, CHECK, CHOICE) or widget.field_flags & pdf.PDF_FIELD_IS_READ_ONLY or \
                    widget.field_type == TEXT and widget.field_flags & pdf.PDF_TX_FIELD_IS_PASSWORD:
                other.add(widget.field_name)
                continue
            found.setdefault(widget.field_name, {"kind": widget.field_type, "label": (widget.field_label or "").strip() or widget.field_name,
                                                 "choices": [c if isinstance(c, str) else c[-1] for c in widget.choice_values or []]})
    return found, len(other-set(found))


def plain(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def match(known, titles):
    """The best column for each field, by its label or name: {field name: column number}."""
    result, free = {}, dict(enumerate(titles))
    for test in (lambda a, b: a == b, lambda a, b: len(min(a, b, key=len)) >= 4 and (a in b or b in a)):
        for name, about in known.items():
            if name in result:
                continue
            for number, title in free.items():
                if plain(title) and any(plain(text) and test(plain(text), plain(title)) for text in (about["label"], name)):
                    result[name] = number
                    del free[number]
                    break
    return result


def width_of(text, size, font="helv"):
    if all(ord(c) < 256 for c in text):
        return pdf.get_text_length(text, font, size)
    with pdf.open() as scratch:
        page = scratch.new_page(width=6000, height=100)
        from html import escape
        page.insert_htmlbox(page.rect, escape(text), css="body{margin:0;font-family:sans-serif;font-size:20px;white-space:nowrap}")
        return max((box[1][2] for box in page.get_bboxlog() if "text" in box[0]), default=0)*size/20


def fitting(text, box, size, lines, font="helv"):
    """The largest letter size up to size that shows the whole text in the box, or None."""
    wide, tall = box.width-5, box.height-3
    pieces = [[width_of(word, 1, font) for word in row.split()] for row in text.split("\n")] if lines else None
    whole = None if lines else width_of(text, 1, font)
    space = pdf.get_text_length(" ", font, 1)
    while size >= 4.5:
        if not lines:
            if whole*size <= wide:
                return size
        else:
            rows = 0
            for row in pieces:
                rows, used = rows+1, 0
                for word in row:
                    need = word*size
                    if used and used+space*size+need > wide:
                        rows, used = rows+1, 0
                    used += need+(space*size if used else 0)
                    if need > wide:
                        rows = 10**6
            if rows*size*1.26 <= tall:
                return size
        size = round(size-.5, 2)
    return None


def fill(doc, values):
    """Write {field name: text}. Returns what could not be written well, in plain words."""
    trouble = []
    for page in doc:
        for xref in [w.xref for w in page.widgets() if w.field_name in values]:
            widget = page.load_widget(xref)
            text = values[widget.field_name]
            name = (widget.field_label or "").strip() or widget.field_name
            if widget.field_type == CHECK:
                word = text.strip().casefold()
                if word not in YES and word not in NO:
                    trouble.append(f"“{name}” is a checkbox, but the list says “{text}”. Use Yes or No.")
                    continue
                widget.field_value = (widget.on_state() or "Yes") if word in YES else "Off"
            elif widget.field_type == CHOICE:
                choices = [c if isinstance(c, str) else c[-1] for c in widget.choice_values or []]
                chosen = next((c for c in choices if plain(c) == plain(text) and text), None)
                if chosen is None:
                    if text:
                        trouble.append(f"“{text}” is not one of the choices of “{name}”.")
                    continue
                widget.field_value = chosen
            else:
                lines = bool(widget.field_flags & pdf.PDF_TX_FIELD_IS_MULTILINE)
                if not lines:
                    text = " ".join(text.split())
                if widget.text_maxlen and len(text) > widget.text_maxlen:
                    trouble.append(f"“{text}” is too long for “{name}”, which has room for {widget.text_maxlen} letters.")
                    text = text[:widget.text_maxlen]
                box = pdf.Rect(widget.rect)
                turned = doc.xref_get_key(xref, "MK/R")[1] in ("90", "270")
                if turned:
                    box = pdf.Rect(0, 0, box.height, box.width)
                usual = widget.text_fontsize or min(12, max(6, box.height*.62))
                if text and not widget.field_flags & pdf.PDF_TX_FIELD_IS_COMB:
                    size = fitting(text, box, usual, lines, {"cour": "cour", "tiro": "tiro"}.get((widget.text_font or "").casefold(), "helv"))
                    if size is None:
                        trouble.append(f"“{text[:40]}{'…' if len(text) > 40 else ''}” does not fit in “{name}”.")
                        size = 4.5
                    if size < usual:
                        # Setting text_fontsize is ignored when the size is stored with the parent field.
                        look = re.sub(r"[\d.]+(\s+Tf)", lambda m: f"{size:g}{m[1]}", papersize.inherited(doc, xref, "DA")[1])
                        if " Tf" in look:
                            doc.xref_set_key(xref, "DA", pdf.get_pdf_str(look))
                            widget = page.load_widget(xref)
                widget.field_value = text or " "
                if not text:
                    # An empty answer is ignored when it is set as text.
                    widget.update()
                    doc.xref_set_key(field_owner(doc, xref), "V", "()")
                    widget = page.load_widget(xref)
            widget.update()
    return trouble


def field_owner(doc, xref):
    from operations import field_owner as owner
    return owner(doc, xref)


def make(raw, titles, rows, columns, folder, stem, naming=None, together=False, fixed=True, password=None, tick=None):
    """Fill the form for every row, in a new folder or as one PDF. Returns (path, number made, problems) or None if stopped."""
    from document import write_copy
    folder, trouble = Path(folder), []
    target, number = folder/(f"{stem} - filled"+(".pdf" if together else "")), 2
    while target.exists():
        target = folder/(f"{stem} - filled ({number})"+(".pdf" if together else ""))
        number += 1
    with TemporaryDirectory(dir=folder, prefix=".mh-fill-") as work, pdf.open() as joined:
        used, inner = set(), Path(work)/"files"
        inner.mkdir()
        for n, row in enumerate(rows):
            if tick and tick(n, len(rows)) is False:
                return None
            with pdf.open("pdf", raw) as doc:
                trouble += [f"Row {n+2}: {text}" for text in fill(doc, {name: row[at] for name, at in columns.items()})]
                if fixed or together:
                    doc.bake(annots=False, widgets=True)
                    doc = pdf.open("pdf", doc.tobytes())
                if together:
                    joined.insert_pdf(doc)
                    continue
                name = file_name(row[naming]) if naming is not None and row[naming] else f"{stem} {n+1:0{max(3, len(str(len(rows))))}d}"
                base, again = name, 2
                while name.casefold() in used:
                    name, again = f"{base} ({again})", again+1
                used.add(name.casefold())
                write_copy(doc, inner/(name+".pdf"), password)
        if tick and tick(len(rows), len(rows)) is False:
            return None
        if together:
            write_copy(joined, Path(work)/"all.pdf", password)
            (Path(work)/"all.pdf").rename(target)
        else:
            inner.rename(target)
    return target, len(rows), trouble


class FillDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win, self.titles, self.rows = window, [], []
        self.known, self.other = fields(window.doc.pdf)
        self.setWindowTitle("Fill from a list")
        self.resize(680, 610)
        col = vbox(self, (24, 20, 24, 18), 12)
        col.addWidget(label("Fill this form for many people", 21, INK, 600))
        tip = label("Use an Excel or CSV list with titles in the first row and one person in each row below. No list yet? Save an empty one that fits this form.", 13, MUTED)
        tip.setWordWrap(True)
        col.addWidget(tip)
        row = hbox(gap=8)
        self.pick_button = button("Choose list…", "FolderOpen", self.pick, "Choose an Excel or CSV file", "outline")
        row.addWidget(self.pick_button)
        row.addWidget(button("Save an empty list…", "Grid2x2", self.save_empty, "An Excel file with a column for every field of this form", "outline"))
        row.addStretch()
        col.addLayout(row)
        self.table = QTableWidget(len(self.known), 2)
        self.table.setHorizontalHeaderLabels(["Field in the form", "Filled with column"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setAccessibleName("Which column fills which field")
        self.boxes = {}
        for n, (name, about) in enumerate(self.known.items()):
            item = QTableWidgetItem(about["label"]+("  (Yes or No)" if about["kind"] == CHECK else ""))
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setToolTip(name)
            self.table.setItem(n, 0, item)
            box = QComboBox()
            box.setAccessibleName(f"Column for {about['label']}")
            box.currentIndexChanged.connect(self.arrange)
            self.boxes[name] = box
            self.table.setCellWidget(n, 1, box)
        col.addWidget(self.table, 1)
        row = hbox(gap=10)
        row.addWidget(label("Save as", 13, INK, 600))
        self.way = QComboBox()
        self.way.addItems(["A PDF for each row", "One PDF with everyone"])
        self.way.setMinimumHeight(33)
        row.addWidget(self.way, 1)
        self.name_label = label("Named after", 13, INK, 600)
        self.naming = QComboBox()
        self.naming.setMinimumHeight(33)
        row.addWidget(self.name_label)
        row.addWidget(self.naming, 1)
        col.addLayout(row)
        self.fixed = QCheckBox("Fix the answers into the pages, so they can’t be changed by clicking")
        self.fixed.setChecked(True)
        col.addWidget(self.fixed)
        self.note = label("", 13, MUTED)
        self.note.setWordWrap(True)
        col.addWidget(self.note)
        row = hbox(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.ok = button("Choose folder…", "Check", self.accept, style="primary")
        row.addWidget(self.ok)
        col.addLayout(row)
        self.way.currentIndexChanged.connect(self.arrange)
        self.show_columns()

    def pick(self, path=None):
        path = path or QFileDialog.getOpenFileName(self, "Choose list", "", "Lists (*.xlsx *.xlsm *.csv *.tsv *.txt)")[0]
        if not path:
            return
        try:
            self.titles, self.rows = read_table(path)
        except PermissionError:
            QMessageBox.warning(self, self.windowTitle(), "This list is open in another program. Close it there, then try again.")
            return
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.pick_button.setText("  "+Path(path).name[:40])
        self.show_columns()

    def show_columns(self):
        found = match(self.known, self.titles)
        for name, box in self.boxes.items():
            box.blockSignals(True)
            box.clear()
            box.addItem("Leave as it is" if self.titles else "Choose a list first", None)
            for n, title in enumerate(self.titles):
                box.addItem(title, n)
            box.setCurrentIndex(found[name]+1 if name in found else 0)
            box.setEnabled(bool(self.titles))
            box.blockSignals(False)
        self.naming.clear()
        self.naming.addItem("Numbers 001, 002…", None)
        for n, title in enumerate(self.titles):
            self.naming.addItem(title, n)
        likely = next((n for n, t in enumerate(self.titles) if re.search(r"\bname\b|नाम", t, re.I)), None)
        self.naming.setCurrentIndex(0 if likely is None else likely+1)
        self.arrange()

    def columns(self):
        return {name: box.currentData() for name, box in self.boxes.items() if box.currentData() is not None}

    def arrange(self, *_):
        together, used, count = self.way.currentIndex() == 1, self.columns(), len(self.rows)
        for item in (self.name_label, self.naming):
            item.setVisible(not together)
        self.fixed.setVisible(not together)
        self.ok.setEnabled(bool(used))
        if not self.titles:
            text = f"This form has {len(self.known)} field{'s' if len(self.known) != 1 else ''} to fill."
        elif not used:
            text = "None of the column titles look like the fields. Choose a column for at least one field."
        else:
            text = f"{count} row{'s' if count != 1 else ''} in the list, {len(used)} of {len(self.known)} fields will be filled."
        if self.other:
            text += f" {self.other} other field{'s' if self.other != 1 else ''}, such as round choice buttons and signatures, will stay as they are."
        self.note.setText(text)

    def save_empty(self, path=None):
        from table_export import write_book
        path = path or QFileDialog.getSaveFileName(self, "Save an empty list", self.win.path.stem+" - list.xlsx", "Excel (*.xlsx)")[0]
        if not path:
            return
        titles, seen = [], set()
        for name, about in self.known.items():
            titles.append(about["label"] if about["label"] not in seen else name)
            seen.add(titles[-1])
        try:
            write_book(path, [("List", [titles])])
        except OSError as exc:
            QMessageBox.warning(self, self.windowTitle(), f"The list could not be saved. If it is open in Excel, close it first.\n\n{exc}")
            return
        self.note.setText(f"Saved {Path(path).name}. Fill it in Excel, one person in each row, then choose it here.")


def run(window):
    if not window.canvas.finish_text():
        return
    dialog = FillDialog(window)
    if not dialog.known:
        dialog.deleteLater()
        window.notice("This PDF has no fields to fill. Make them first with Find fields or Text field.")
        return
    done = dialog.exec()
    titles, rows, columns = dialog.titles, dialog.rows, dialog.columns()
    naming, together, fixed = dialog.naming.currentData(), dialog.way.currentIndex() == 1, dialog.fixed.isChecked()
    dialog.deleteLater()
    if not done:
        return
    folder = QFileDialog.getExistingDirectory(window, "Choose a destination folder", str(window.path.parent) if window.path.is_absolute() else "")
    if not folder:
        return
    progress = QProgressDialog("Filling…", "Cancel", 0, len(rows), window)
    progress.setWindowTitle("Fill from a list")
    progress.setWindowModality(Qt.WindowModality.ApplicationModal)
    progress.setMinimumDuration(300)
    progress.setAutoReset(False)

    def tick(done, total):
        progress.setLabelText(f"Filling…   {done} of {total}")
        progress.setValue(done)
        QApplication.processEvents()
        return not progress.wasCanceled()
    try:
        result = make(window.doc.pdf.tobytes(no_new_id=True), titles, rows, columns, folder, window.path.stem, naming, together, fixed, window.doc.password, tick)
    except Exception as exc:
        window.error(exc)
        return
    finally:
        progress.close()
        progress.deleteLater()
    if not result:
        window.notice("Stopped. Nothing was saved.")
        return
    path, count, trouble = result
    window.notice(f"Filled the form {count} time{'s' if count != 1 else ''}: {path}")
    if trouble:
        more = f"\n\nand {len(trouble)-12} more." if len(trouble) > 12 else ""
        QMessageBox.warning(window, "Fill from a list", "The files were made, but check these answers:\n\n"+"\n".join(trouble[:12])+more)
    window.show_export_result(path)
