"""A document-wide index of PDF comments."""
from dataclasses import dataclass
import csv
from pathlib import Path
import pymupdf as pdf
import theme
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,QLineEdit,QListWidget,QListWidgetItem,QInputDialog,QMessageBox,QFileDialog)
from widgets import vbox,hbox,label,button,INK,MUTED,icon


@dataclass
class Comment:
    page: int
    xref: int
    kind: str
    text: str
    author: str
    modified: str


def comments(document):
    found=[]
    for index,page in enumerate(document):
        for annotation in page.annots():
            info=annotation.info
            if annotation.type[0]==pdf.PDF_ANNOT_POPUP:
                continue
            found.append(Comment(index,annotation.xref,annotation.type[1],
                                 info.get("content",""),info.get("title",""),info.get("modDate","")))
    return found


def update_comment(document,page_index,xref,text):
    page=document[page_index]
    annotation=page.load_annot(xref)
    if annotation is None:
        raise ValueError("This comment no longer exists.")
    annotation.set_info(content=text)
    annotation.update()


class ReviewDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("Comments")
        self.resize(680,505)
        col=vbox(self,(22,20,22,20),12)
        col.addWidget(label("Comments",22,INK,600))
        self.search=QLineEdit()
        self.search.setPlaceholderText("Filter by note, author or page number")
        self.search.setAccessibleName("Filter comments")
        self.search.setClearButtonEnabled(True)
        col.addWidget(self.search)
        self.list=QListWidget()
        self.list.setWordWrap(True)
        self.list.setStyleSheet(theme.sheet("QListWidget::item{padding:11px;border-bottom:1px solid #ececec} QListWidget::item:selected{background:#fbe3e3;color:#0d4134}"))
        self.list.setAccessibleName("Document comments")
        col.addWidget(self.list,1)
        self.status=label("",13,MUTED)
        col.addWidget(self.status)
        row=hbox(gap=7)
        self.edit=button("Edit note","Pencil",self.edit_comment,style="outline")
        row.addWidget(self.edit)
        row.addWidget(button("Export list","FileOutput",self.export_list))
        row.addStretch()
        row.addWidget(button("Close",None,self.reject))
        self.go=button("Go to page","ArrowRight",self.jump,style="primary")
        row.addWidget(self.go)
        col.addLayout(row)
        self.search.textChanged.connect(self.filter)
        self.list.itemSelectionChanged.connect(self.selection)
        self.list.itemDoubleClicked.connect(self.jump)
        self.reload()

    def reload(self):
        self.notes=comments(self.parent().doc.pdf)
        self.filter()

    def selected(self):
        item=self.list.currentItem()
        return self.notes[item.data(Qt.ItemDataRole.UserRole)] if item else None

    def filter(self):
        self.list.clear()
        tokens=self.search.text().casefold().split()
        for index,note in enumerate(self.notes):
            title=f"Page {note.page+1}  ·  {note.kind}"
            if note.author:
                title += "  ·  "+note.author
            haystack=title+" "+note.text
            if all(token in haystack.casefold() for token in tokens):
                item=QListWidgetItem(title+"\n"+(note.text or "(No comment text)"),self.list)
                item.setData(Qt.ItemDataRole.UserRole,index)
        count=self.list.count()
        self.status.setText(f"{count} of {len(self.notes)} comments" if self.notes
                            else "No comments in this PDF. Use Comment > Note to add one.")
        if count:
            self.list.setCurrentRow(0)
        self.selection()

    def selection(self):
        selected=self.selected()
        self.edit.setEnabled(bool(selected))
        self.go.setEnabled(bool(selected))

    def jump(self,*_):
        note=self.selected()
        if note:
            self.parent().go(note.page)
            self.accept()

    def edit_comment(self):
        note=self.selected()
        if not note:
            return
        value,ok=QInputDialog.getMultiLineText(self,"Edit comment",f"Page {note.page+1}",note.text)
        if ok and value!=note.text:
            win=self.parent()
            if win.change(lambda:update_comment(win.doc.pdf,note.page,note.xref,value)):
                self.reload()

    def export_list(self):
        path=QFileDialog.getSaveFileName(self,"Export comments",
            str(self.parent().path.with_name(self.parent().path.stem+" - comments.csv")),
            "CSV file (*.csv)")[0]
        if not path:
            return
        path=Path(path)
        if path.suffix.casefold()!=".csv":
            path=path.with_name(path.name+".csv")
            if path.exists():
                opts=QMessageBox.StandardButton
                if QMessageBox.question(self,"Replace file",f"Replace {path.name}?",
                    opts.Yes|opts.No,opts.No)!=opts.Yes:
                    return
        from tempfile import NamedTemporaryFile
        import os
        temporary=None
        try:
            with NamedTemporaryFile(mode="w",encoding="utf-8-sig",newline="",
                                    dir=path.parent,suffix=".csv",delete=False) as output:
                temporary=Path(output.name)
                writer=csv.writer(output)
                writer.writerow(["Page","Type","Author","Comment","Modified"])
                for note in self.notes:
                    row=[note.page+1,note.kind,note.author,note.text,note.modified]
                    # Spreadsheet apps may interpret leading formula markers.
                    writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@"))
                                     else v for v in row])
            os.replace(temporary,path)
            self.status.setText("Exported "+str(path))
        except Exception as exc:
            QMessageBox.warning(self,"Export comments",str(exc))
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

