"""A movable table with editable cells, stored in the mark's private metadata."""
from html import escape
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QTableWidget,QTableWidgetItem,
                               QVBoxLayout,QHBoxLayout,QPushButton,QCheckBox,QLabel,QSpinBox)


class Grid(QDialog):
    def __init__(self,parent,meta=None):
        super().__init__(parent)
        self.setWindowTitle("Edit table" if meta else "Add table")
        self.resize(650,410)
        meta = meta or {}
        rows = meta.get("cells",[[""]*3 for _ in range(4)])
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Type in cells. Drag the numbered borders to resize rows and columns."))
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.cells = t = QTableWidget(len(rows),len(rows[0]))
        for axis in ("row","column"):
            for add in (True,False):
                b = QPushButton(("Add " if add else "Remove ")+axis)
                b.clicked.connect(lambda checked=False,k=axis,a=add:self.adjust(k,a))
                actions.addWidget(b)
        layout.addWidget(t)
        for r,row in enumerate(rows):
            for c,value in enumerate(row):
                t.setItem(r,c,QTableWidgetItem(value))
        for i,x in enumerate(meta.get("widths",[])):
            t.setColumnWidth(i,x)
        for i,y in enumerate(meta.get("heights",[])):
            t.setRowHeight(i,y)
        t.setCurrentCell(0,0)
        self.header = QCheckBox("Shade first row")
        self.header.setChecked(meta.get("header",True))
        actions = QHBoxLayout()
        layout.addLayout(actions)
        actions.addWidget(self.header)
        self.size = QSpinBox()
        self.size.setRange(6,48)
        self.size.setValue(meta.get("size",12))
        self.size.setSuffix(" pt")
        actions.addWidget(self.size)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        actions.addWidget(buttons)

    def adjust(self,axis,add):
        t = self.cells
        row = axis=="row"
        n = t.rowCount() if row else t.columnCount()
        pos = max(0,t.currentRow() if row else t.currentColumn())
        if add and n<(50 if row else 20):
            (t.insertRow if row else t.insertColumn)(pos+1)
            t.setCurrentCell(pos+1,t.currentColumn()) if row else t.setCurrentCell(t.currentRow(),pos+1)
        elif not add and n>1:
            (t.removeRow if row else t.removeColumn)(pos)

    def values(self):
        t = self.cells
        rows,cols = range(t.rowCount()),range(t.columnCount())
        return dict(kind="Table",header=self.header.isChecked(),size=self.size.value(),
                    cells=[[t.item(r,c).text() if t.item(r,c) else "" for c in cols] for r in rows],
                    widths=[t.columnWidth(c) for c in cols],heights=[t.rowHeight(r) for r in rows])


def draw(page,meta):
    widths,heights = meta["widths"],meta["heights"]
    y = 0
    for r,row in enumerate(meta["cells"]):
        h = page.rect.height*heights[r]/sum(heights)
        x = 0
        for c,value in enumerate(row):
            w = page.rect.width*widths[c]/sum(widths)
            head = r==0 and meta["header"]
            page.draw_rect((x,y,x+w,y+h),color=(.32,.36,.44),width=.65,
                           fill=(.95,.89,.89) if head else (1,1,1))
            if value:
                pad = min(3,w/8,h/8)
                css = "body{margin:0;font-family:sans-serif;font-size:%dpt;font-weight:%s}" % (meta["size"],"bold" if head else "normal")
                spare,_ = page.insert_htmlbox((x+pad,y+pad,x+w-pad,y+h-pad),escape(value).replace("\n","<br>"),css=css)
                if spare<0:
                    raise ValueError("Make the table larger or shorten the cell text.")
            x += w
        y += h
