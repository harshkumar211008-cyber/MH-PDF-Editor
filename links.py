"""Links on a page: to a website, an e-mail address or another page of the PDF."""
import re

import pymupdf as pdf
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QCheckBox, QLineEdit, QMessageBox, QSpinBox

import objects
from studio import Sheet
from widgets import button

KINDS = ("A website", "An e-mail address", "A page in this PDF")


def address(text, kind=0):
    """The full address for what a person typed, for example example.com."""
    text = text.strip()
    if kind == 1:
        text = re.sub(r"^mailto:", "", text, flags=re.I)
        if not re.fullmatch(r"[^\s@<>\"]+@[^\s@<>\"]+\.[^\s@<>\".]+", text):
            raise ValueError("Type a full e-mail address, for example name@example.com.")
        return "mailto:"+text
    found = re.match(r"([a-z][a-z0-9+.-]*):(?!\d)", text, re.I)
    if found and found[1].lower() not in ("http", "https"):
        raise ValueError("Only website addresses that start with http or https can be used.")
    if not found:
        text = "https://"+text.lstrip("/")
    if not re.fullmatch(r"https?://[^\s/?#<>\"]*[^\s/?#<>\".]\.[^\s/?#<>\".][^\s<>\"]*|https?://localhost[^\s<>\"]*", text, re.I):
        raise ValueError("Type a full website address, for example www.example.com.")
    return text


def guess(text):
    """What the linked words themselves suggest: (kind, text) or None."""
    text = text.strip(" \n\t.,;()<>")
    for kind, shape in ((1, r"(mailto:)?[^\s@]+@[^\s@]+\.[a-z]{2,}"), (0, r"(https?://|www\.)\S+|[\w-]+(\.[\w-]+)*\.(com|org|net|in|gov|edu|io|co|info)(/\S*)?")):
        if re.fullmatch(shape, text, re.I):
            return kind, text
    return None


def add(doc, index, boxes, target):
    """Make displayed areas of a page clickable. The target is a page number from 0, or an address."""
    page = doc[index]
    made = []
    for box in boxes:
        area = pdf.Rect(box) & page.rect
        if area.is_empty or min(area.width, area.height) < 1:
            raise ValueError("Drag a larger area.")
        if isinstance(target, int):
            goal = doc[target]
            top = pdf.Point(0, 0)*~objects.display_matrix(goal)
            where = f"/Dest[{goal.xref} 0 R/XYZ {top.x:.2f} {top.y:.2f} 0]"
        else:
            where = f"/A<</S/URI/URI{pdf.get_pdf_str(bytes(QUrl(target).toEncoded()).decode('ascii'))}>>"
        xref = doc.get_new_xref()
        doc.update_object(xref, f"<</Type/Annot/Subtype/Link/F 4/Border[0 0 0]/Rect{objects.pdf_rect(page, area)}{where}>>")
        made.append(xref)
    objects.set_refs(doc, page, objects.annotation_refs(doc, page)+made)
    objects.refresh(doc)


def remove(page, xref):
    link = next((x for x in page.get_links() if x["xref"] == xref), None)
    if link is None:
        raise ValueError("This link no longer exists.")
    page.delete_link(link)


class LinkDialog(Sheet):
    """Ask where a link goes. Afterwards `target` holds the answer, or None if the link should be removed."""
    def __init__(self, parent, link=None, words=""):
        super().__init__(parent, "Change link" if link else "Add link", "Clicking this place in the PDF will open the link.")
        self.pages, self.target = len(parent.doc.pdf), None
        self.kind = self.choice("Opens", KINDS)
        self.text = QLineEdit()
        self.text.setAccessibleName("Address")
        self.form.addRow("Address", self.text)
        self.page = QSpinBox()
        self.page.setRange(1, self.pages)
        self.page.setSuffix(f"  of {self.pages}")
        self.form.addRow("Page", self.page)
        self.line = QCheckBox("Draw a blue line below the words")
        if words and not link:
            self.form.addRow("", self.line)
        self.kind.currentIndexChanged.connect(self.arrange)
        found = guess(words)
        if link and link["kind"] == pdf.LINK_GOTO:
            self.kind.setCurrentIndex(2)
            self.page.setValue(link["page"]+1)
        elif link or found:
            mail = link["uri"].lower().startswith("mailto:") if link else found[0] == 1
            self.kind.setCurrentIndex(int(mail))
            self.text.setText(re.sub("^mailto:", "", link["uri"] if link else found[1], flags=re.I))
        self.arrange()
        self.finish("Save" if link else "Add link")
        if link:
            self.bin = button("Remove link", "Trash2", self.drop)
            self.col.itemAt(self.col.count()-1).layout().insertWidget(0, self.bin)
        self.text.selectAll()
        (self.page if self.kind.currentIndex() == 2 else self.text).setFocus()

    def arrange(self):
        kind = self.kind.currentIndex()
        self.form.setRowVisible(self.text, kind != 2)
        self.form.setRowVisible(self.page, kind == 2)
        self.text.setPlaceholderText(("www.example.com", "name@example.com", "")[kind])

    def drop(self):
        self.target = None
        super().accept()

    def accept(self):
        kind = self.kind.currentIndex()
        try:
            self.target = self.page.value()-1 if kind == 2 else address(self.text.text(), kind)
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            self.text.setFocus()
            return
        super().accept()
