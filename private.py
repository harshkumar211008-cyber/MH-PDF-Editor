"""Find private details, such as phone numbers and ID numbers, and remove them for good."""
from dataclasses import dataclass, field
import re

import pymupdf as pdf
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QLineEdit, QMessageBox, QTreeWidget, QTreeWidgetItem

import attachments
from document import raw_bytes
import joined
import objects
import redaction
from widgets import INK, MUTED, button, hbox, label, vbox

OWN = "Your own words"
KINDS = (
    ("E-mail addresses", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("Card numbers", r"(?<![\d.])\d(?:[ -]?\d){12,18}(?![\d.]?\d)"),
    ("Aadhaar numbers", r"(?<![\d-])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?![ -]?\d)"),
    ("PAN numbers", r"(?<![A-Za-z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Za-z0-9])"),
    ("Bank codes (IFSC)", r"(?<![A-Za-z0-9])[A-Z]{4}0[A-Z0-9]{6}(?![A-Za-z0-9])"),
    ("Phone numbers", r"(?<![\d+-])(?:(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}|\+\d{1,3}[ -]?\(?\d{1,4}\)?(?:[ -]?\d{2,4}){2,4}|0\d{2,4}[ -]\d{6,8}|\(\d{3}\) ?\d{3}-\d{4}|\d{3}-\d{3}-\d{4})(?![\d-])"),
)
FIELD, NOTE, LINK, ABOUT = "form answer", "comment", "link", "file details"


@dataclass
class Hit:
    kind: str
    text: str
    page: int                           # -1 for the details of the file itself
    boxes: list = field(default_factory=list)
    where: str = ""                     # "" for words on the page
    xref: int = 0


def luhn(digits):
    total = 0
    for n, digit in enumerate(reversed(digits)):
        value = int(digit)*(2 if n % 2 else 1)
        total += value-9 if value > 9 else value
    return total % 10 == 0


def verhoeff(digits):
    """The check digit that every Aadhaar number has."""
    def times(a, b):
        return (a+b) % 5 if a < 5 and b < 5 else 5+(a+b) % 5 if a < 5 else 5+(a-b) % 5 if b < 5 else (a-b) % 5
    turn, check = (1, 5, 7, 6, 2, 8, 3, 0, 9, 4), 0
    for n, digit in enumerate(reversed(digits)):
        value = int(digit)
        for _ in range(n % 8):
            value = turn[value]
        check = times(check, value)
    return check == 0


def matches(text, own=()):
    """(kind, start, end) for everything private in a piece of text."""
    found = []
    def free(a, b):
        return all(b <= x or a >= y for _, x, y in found)
    for words in own:
        shape = r"\s+".join(map(re.escape, words.split()))
        shape = (r"(?<!\w)" if words[0].isalnum() else "")+shape+(r"(?!\w)" if words[-1].isalnum() else "")
        for m in re.finditer(shape, text, re.I):
            if free(*m.span()):
                found.append((OWN, *m.span()))
    for kind, shape in KINDS:
        for m in re.finditer(shape, text):
            digits = re.sub(r"\D", "", m[0])
            if kind == "Card numbers" and not (luhn(digits) and len(set(digits)) > 1):
                continue
            # Twelve digits in one piece can be any number. In groups of four they look like an Aadhaar number.
            if kind == "Aadhaar numbers" and m[0].isdigit() and not verhoeff(digits):
                continue
            if free(*m.span()):
                found.append((kind, *m.span()))
    return sorted(found, key=lambda f: f[1])


def on_page(page, own):
    """Private words printed on the page. Boxes are in the page's own, unturned coordinates."""
    hits, back = [], page.derotation_matrix
    # Form answers and comments are looked at separately, so only the page itself is read here.
    text = pdf.TextPage(page.get_displaylist(annots=False).get_textpage(pdf.TEXT_PRESERVE_WHITESPACE | pdf.TEXT_PRESERVE_LIGATURES | pdf.TEXT_MEDIABOX_CLIP))
    for block in text.extractRAWDICT()["blocks"]:
        chars = []
        for n, line in enumerate(block.get("lines", [])):
            for span in line["spans"]:
                chars += [(c["c"].replace("\xa0", " "), (pdf.Rect(c["bbox"])*back).normalize(), n) for c in span["chars"]]
            chars.append(("\n", None, n))
        text = "".join(c[0] if len(c[0]) == 1 else c[0][:1] or " " for c in chars)
        for kind, a, b in matches(text, own):
            lines = {}
            for _, box, n in chars[a:b]:
                if box is not None:
                    lines[n] = lines[n] | box if n in lines else pdf.Rect(box)
            hits.append(Hit(kind, " ".join(text[a:b].split()), page.number, list(lines.values())))
    # Joined scripts are stored word by word, so they are searched in their own way.
    for words in own:
        if joined.JOINED.search(words) and not any(h.kind == OWN and h.text == words for h in hits):
            hits += [Hit(OWN, words, page.number, [pdf.Rect(box)]) for box in joined.find(page, words)]
    return hits


def find(doc, own=(), tick=None):
    """Everything private in the document, also in form answers, comments, links and file details."""
    hits = []
    for number in range(len(doc)):
        if tick and tick(number, number) is False:
            raise ValueError("Stopped. Nothing was changed.")
        page = doc[number]
        hits += on_page(page, own)
        for widget in page.widgets():
            for kind, a, b in matches(str(widget.field_value or ""), own):
                hits.append(Hit(kind, str(widget.field_value)[a:b], number, [], FIELD, widget.xref))
        for annotation in page.annots():
            if annotation.type[0] in (pdf.PDF_ANNOT_WIDGET, pdf.PDF_ANNOT_FILE_ATTACHMENT):
                continue
            info = annotation.info
            meta = objects.read(doc, annotation.xref)
            text = "\n".join(filter(None, (info.get("content"), info.get("subject"), info.get("title"))))
            for kind, a, b in matches(text, own):
                hits.append(Hit(kind, " ".join(text[a:b].split()), number, [], "added text" if meta else NOTE, annotation.xref))
        for link in page.get_links():
            uri = re.sub(r"^(mailto|tel):", "", link.get("uri") or "", flags=re.I)
            for kind, a, b in matches(uri.replace("%20", " "), own):
                hits.append(Hit(kind, uri[a:b], number, [], LINK, link["xref"]))
    for key, value in (doc.metadata or {}).items():
        if key in ("title", "author", "subject", "keywords") and value:
            for kind, a, b in matches(value, own):
                hits.append(Hit(kind, value[a:b], -1, [], ABOUT))
    return hits


def empty_fields(doc, xrefs):
    """Clear form answers, everywhere the same field is shown."""
    if not xrefs:
        return
    from operations import field_owner
    owners = {field_owner(doc, xref) for xref in xrefs}
    for owner in owners:
        doc.xref_set_key(owner, "V", "()")
        for key in ("DV", "RV"):
            doc.xref_set_key(owner, key, "null")
    for page in doc:
        for xref in [widget.xref for widget in page.widgets()]:
            if field_owner(doc, xref) in owners:
                if xref not in owners:
                    for key in ("V", "DV", "RV"):
                        doc.xref_set_key(xref, key, "null")
                page.load_widget(xref).update()


def remove(doc, hits, tick=None):
    """Delete the chosen details from the file, not just cover them."""
    by_page = {}
    for hit in hits:
        by_page.setdefault(hit.page, []).append(hit)
    if -1 in by_page:
        gone = {h.text for h in by_page.pop(-1)}
        meta = dict(doc.metadata)
        for key, value in meta.items():
            if value and any(text in value for text in gone):
                meta[key] = ""
        doc.set_metadata(meta)
        doc.del_xml_metadata()
    empty_fields(doc, {h.xref for h in hits if h.where == FIELD})
    for done, (number, group) in enumerate(sorted(by_page.items())):
        if tick and tick(done, number) is False:
            raise ValueError("Stopped. Nothing was changed.")
        page = doc[number]
        if any(page.annots(types=[pdf.PDF_ANNOT_REDACT])):
            raise ValueError(f"Page {number+1} has unfinished redactions from another program. Finish them there first.")
        for xref in {h.xref for h in group if h.where == LINK}:
            link = next((x for x in page.get_links() if x["xref"] == xref), None)
            if link:
                page.delete_link(link)
        for xref in {h.xref for h in group if h.where == NOTE}:
            page.delete_annot(page.load_annot(xref))
        for xref in {h.xref for h in group if h.where == "added text"}:
            objects.remove(doc, doc[number], xref)
        page = doc[number]
        boxes = [box for h in group for box in h.boxes]
        if not boxes:
            continue
        scan = any((pdf.Rect(i["bbox"]) & page.rect).get_area() > page.rect.get_area()*.5 for i in page.get_image_info())
        for box in boxes:
            # Lines of text can overlap a little. Letters are removed if the box touches them, so it stays inside its line.
            trim = 0 if scan else box.height*.16
            page.add_redact_annot(box+(.2, trim, -.2, -trim), fill=(0, 0, 0), cross_out=False)
        redaction.apply(page, images=pdf.PDF_REDACT_IMAGE_PIXELS, graphics=pdf.PDF_REDACT_LINE_ART_NONE)


class PrivateDialog(QDialog):
    """Shows what was found. `chosen()` gives the ticked details."""
    def __init__(self, window):
        super().__init__(window)
        self.win, self.hits = window, []
        self.setWindowTitle("Hide private details")
        self.resize(640, 600)
        col = vbox(self, (24, 20, 24, 18), 13)
        col.addWidget(label("Hide private details", 21, INK, 600))
        tip = label("Finds phone numbers, e-mail addresses and ID numbers. Untick what should stay. The rest is deleted from the PDF and marked in black.", 13, MUTED)
        tip.setWordWrap(True)
        col.addWidget(tip)
        row = hbox(gap=8)
        self.own = QLineEdit()
        self.own.setPlaceholderText("Also hide these words, for example: Asha Verma, 12 Hill Road")
        self.own.setAccessibleName("Other words to hide, separated by commas")
        self.own.setMinimumHeight(34)
        self.own.returnPressed.connect(self.search)
        row.addWidget(self.own, 1)
        self.again = button("Search", "Search", self.search, "Search again with these words", "outline")
        self.again.setAutoDefault(False)
        row.addWidget(self.again)
        col.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Found", "Where"])
        self.tree.setColumnWidth(0, 390)
        self.tree.setAccessibleName("Private details that were found")
        self.tree.itemChanged.connect(self.count)
        self.tree.itemClicked.connect(self.show_page)
        col.addWidget(self.tree, 1)
        self.files = attachments.listed(window.doc.pdf)
        self.remove_files = QCheckBox("Remove all attached files from this PDF")
        self.remove_files.setVisible(bool(self.files))
        self.remove_files.toggled.connect(self.count)
        if self.files:
            count = len(self.files)
            summary = "1 attached file" if count == 1 else f"{count} attached files"
            warning = label(f"{summary} found. Their contents were not searched. Review them in the Files panel before sharing.", 13, INK)
            warning.setWordWrap(True)
            col.addWidget(warning)
            self.remove_files.setAccessibleDescription(warning.text())
        col.addWidget(self.remove_files)
        self.note = label("", 13, MUTED)
        self.note.setWordWrap(True)
        col.addWidget(self.note)
        row = hbox(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.ok = button("Hide permanently", "Check", self.accept, style="primary")
        self.ok.setAutoDefault(False)
        row.addWidget(self.ok)
        col.addLayout(row)
        self.search()

    def words(self):
        return [w for w in (" ".join(part.split()) for part in self.own.text().split(",")) if w]

    def search(self):
        doc, kept = self.win.doc.pdf, {self.key(h) for h in self.hits}-{self.key(h) for h in self.chosen()} if self.hits else set()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.hits = find(doc, self.words())
            blank = [n+1 for n in range(len(doc)) if not doc[n].get_text().strip() and doc[n].get_images()]
        finally:
            QApplication.restoreOverrideCursor()
        self.tree.blockSignals(True)
        self.tree.clear()
        for kind in (OWN,)+tuple(k for k, _ in KINDS):
            group = [n for n, h in enumerate(self.hits) if h.kind == kind]
            if not group:
                continue
            parent = QTreeWidgetItem(self.tree, [f"{kind}  ({len(group)})", ""])
            parent.setFlags(parent.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            for n in group:
                hit = self.hits[n]
                place = "File details" if hit.page < 0 else f"Page {hit.page+1}"+(f", {hit.where}" if hit.where else "")
                item = QTreeWidgetItem(parent, [hit.text, place])
                item.setData(0, Qt.ItemDataRole.UserRole, n)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Unchecked if self.key(hit) in kept else Qt.CheckState.Checked)
            parent.setExpanded(len(group) <= 40)
        self.tree.blockSignals(False)
        if blank:
            pages = ", ".join(map(str, blank[:8]))+(" and more" if len(blank) > 8 else "")
            self.warning = f"Page{'s' if len(blank) > 1 else ''} {pages} can’t be searched because the words are a picture. Use Document > Recognize text first."
        else:
            self.warning = "" if self.hits or self.files else "Nothing was found. Type names or other words above to look for them too."
        self.count()

    @staticmethod
    def key(hit):
        return hit.kind, hit.text, hit.page, hit.where, hit.xref, tuple(round(v) for box in hit.boxes for v in box)

    def chosen(self):
        result = []
        for n in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(n)
            result += [self.hits[parent.child(i).data(0, Qt.ItemDataRole.UserRole)] for i in range(parent.childCount())
                       if parent.child(i).checkState(0) == Qt.CheckState.Checked]
        return result

    def count(self, *_):
        number = len(self.chosen())
        remove_files = self.remove_files.isChecked()
        self.ok.setEnabled(number > 0 or remove_files)
        self.ok.setText(f"  Hide {number} permanently" if number else "  Hide permanently")
        if remove_files:
            self.ok.setText("  Hide details and remove files" if number else "  Remove attached files")
        self.note.setText(self.warning)
        self.note.setVisible(bool(self.warning))

    def show_page(self, item, *_):
        n = item.data(0, Qt.ItemDataRole.UserRole)
        if n is not None and self.hits[n].page >= 0:
            self.win.go(self.hits[n].page)
            if self.hits[n].boxes:
                self.win.canvas.reveal(self.hits[n].page, (self.hits[n].boxes[0]*self.win.doc.pdf[self.hits[n].page].rotation_matrix).normalize())


def embedded_files_remain(doc):
    """Check a compact copy, since unreferenced file streams remain in memory until save."""
    with pdf.open(stream=raw_bytes(doc), filetype="pdf") as twin:
        data = twin.tobytes(garbage=2)
    with pdf.open(stream=data, filetype="pdf") as saved:
        for xref in range(1, saved.xref_length()):
            if saved.xref_get_key(xref, "Type")[1] == "/EmbeddedFile" or saved.xref_get_key(xref, "EF")[0] in ("dict", "xref"):
                return True
    return False


def run(window):
    if not window.canvas.finish_text():
        return
    dialog = PrivateDialog(window)
    done, chosen, own = dialog.exec(), dialog.chosen(), dialog.words()
    files = dialog.files if dialog.remove_files.isChecked() else []
    dialog.deleteLater()
    if not done or not (chosen or files):
        return
    doc = window.doc
    pages = sorted({h.page for h in chosen if h.page >= 0}) or [0]
    signature = lambda h: (h.kind, h.text, h.page, h.where)

    def remove_files():
        for item in files:
            attachments.remove(doc.pdf, item)
        if attachments.listed(doc.pdf) or embedded_files_remain(doc.pdf):
            raise ValueError("Some attached files could not be removed. Nothing was changed.")

    def work(tick):
        allowed = {}
        for hit in find(doc.pdf, own):
            allowed[signature(hit)] = allowed.get(signature(hit), 0)+1
        for hit in chosen:
            allowed[signature(hit)] -= 1
        if files:
            remove_files()
        remove(doc.pdf, chosen, tick)
        # Search once more, so that nothing is left by mistake.
        for hit in find(doc.pdf, own):
            allowed[signature(hit)] = allowed.get(signature(hit), 0)-1
        left = [key for key, number in allowed.items() if number < 0]
        if left:
            raise ValueError(f"“{left[0][1]}” on page {left[0][2]+1} could not be removed completely, so nothing was changed. Use Redact on that place.")
    if chosen:
        # over_pages wraps both operations in one document change with rollback.
        if not window.over_pages("Hiding private details…", pages, work):
            return
        window.sync(True)
    elif not window.change(remove_files, structure=True):
        return
    result = []
    if chosen:
        result.append(f"{len(chosen)} detail{'s' if len(chosen) != 1 else ''} deleted from this PDF.")
    if files:
        result.append(f"{len(files)} attached file{'s' if len(files) != 1 else ''} removed. Ctrl+Z restores this entire change.")
    elif attachments.listed(doc.pdf):
        result.append("Attached files remain in the PDF. Their contents were not searched.")
    result.append("Check the pages before sharing. Pictures, signatures and unusual spellings can be missed.")
    QMessageBox.information(window, "Hide private details", " ".join(result) +
                            "\n\nUse Save as to keep the original. If you save over it, a backup stays in Data\\Backups.")
