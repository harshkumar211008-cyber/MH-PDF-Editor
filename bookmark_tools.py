"""Bookmark hierarchy editing with destinations preserved."""
import theme
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog,QTreeWidget,QTreeWidgetItem,QHeaderView,QInputDialog,QMessageBox
from widgets import vbox,hbox,label,button,INK,MUTED


def branch_end(toc,index):
    if not 0<=index<len(toc):
        raise ValueError("Select a bookmark.")
    level=toc[index][0]
    end=index+1
    while end<len(toc) and toc[end][0]>level:
        end+=1
    return end


def rename_bookmark(document,index,title):
    title=title.strip()
    if not title:
        raise ValueError("Enter a bookmark name.")
    toc=document.get_toc(False)
    branch_end(toc,index)
    toc[index][1]=title
    document.set_toc(toc)


def remove_branch(document,index):
    toc=document.get_toc(False)
    end=branch_end(toc,index)
    document.set_toc(toc[:index]+toc[end:])


class BookmarkDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("Bookmarks")
        self.resize(660,490)
        col=vbox(self,(22,20,22,20),12)
        col.addWidget(label("Bookmarks",22,INK,600))
        col.addWidget(label("Double-click a bookmark to go to its page.",13,MUTED))
        self.tree=QTreeWidget()
        self.tree.setHeaderLabels(["Bookmark","Page"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setAccessibleName("Document bookmarks")
        self.tree.setStyleSheet(theme.sheet("QTreeWidget{border:1px solid #e0e0e0;border-radius:7px} QTreeWidget::item{padding:8px} QTreeWidget::item:selected{background:#fbe3e3;color:#0c513f}"))
        col.addWidget(self.tree,1)
        actions=hbox(gap=6)
        actions.addWidget(button("Add","BookmarkPlus",self.add,style="outline"))
        self.rename_button=button("Rename","Pencil",self.rename,style="outline")
        self.remove_button=button("Remove","Trash2",self.remove,style="outline")
        find=button("Find headings","ListOrdered",self.find,"Make bookmarks from the headings in the text","outline")
        actions.addWidget(find)
        actions.addWidget(self.rename_button)
        actions.addWidget(self.remove_button)
        actions.addStretch()
        actions.addWidget(button("Close",None,self.reject))
        self.go_button=button("Go to","ArrowRight",self.jump,style="primary")
        actions.addWidget(self.go_button)
        col.addLayout(actions)
        self.tree.itemSelectionChanged.connect(self.selection)
        self.tree.itemDoubleClicked.connect(self.jump)
        self.reload()

    def reload(self,selected=0):
        self.toc=self.parent().doc.pdf.get_toc(False)
        self.tree.clear()
        stack=[]
        chosen=None
        for index,(level,title,page,*_) in enumerate(self.toc):
            while len(stack)>=level:
                stack.pop()
            parent=stack[-1] if stack else self.tree
            item=QTreeWidgetItem(parent,[title,str(page) if page>0 else ""])
            item.setData(0,Qt.ItemDataRole.UserRole,index)
            stack.append(item)
            if index==selected:
                chosen=item
        self.tree.expandAll()
        if chosen:
            self.tree.setCurrentItem(chosen)
        self.selection()

    def selected(self):
        item=self.tree.currentItem()
        return item.data(0,Qt.ItemDataRole.UserRole) if item else None

    def selection(self):
        index=self.selected()
        self.rename_button.setEnabled(index is not None)
        self.remove_button.setEnabled(index is not None)
        self.go_button.setEnabled(index is not None and self.toc[index][2]>0)

    def jump(self,*_):
        index=self.selected()
        if index is not None and self.toc[index][2]>0:
            self.parent().go(self.toc[index][2]-1)
            self.accept()

    def add(self):
        win=self.parent()
        title,ok=QInputDialog.getText(self,"Add bookmark","Name",text=f"Page {win.doc.index+1}")
        if ok and title.strip():
            toc=win.doc.pdf.get_toc(False)+[[1,title.strip(),win.doc.index+1]]
            if win.change(lambda:win.doc.pdf.set_toc(toc)):
                self.reload(len(toc)-1)

    def find(self):
        import parts
        win=self.parent()
        options=QMessageBox.StandardButton
        if self.toc and QMessageBox.question(self,"Find headings",f"Replace the {len(self.toc)} bookmark{'s' if len(self.toc)!=1 else ''} of this PDF with new ones made from its headings?",
                                             options.Yes|options.No,options.No)!=options.Yes:
            return
        found=[]
        def work(tick):
            found[:]=parts.headings(win.doc.pdf,tick)
            if not found:
                raise ValueError("No headings were found. Headings are lines that are larger or bolder than the rest. On scans, use Document > Recognize text first.")
            win.doc.pdf.set_toc(found)
        if win.over_pages("Looking for headings…",list(range(len(win.doc.pdf))),work):
            win.sync(True,stay=True)
            self.reload()
            win.notice(f"Made {len(found)} bookmark{'s' if len(found)!=1 else ''} from headings. Rename or remove the ones you don’t want.")

    def rename(self):
        index=self.selected()
        if index is None:
            return
        title,ok=QInputDialog.getText(self,"Rename bookmark","Name",text=self.toc[index][1])
        if ok and title.strip() and title.strip()!=self.toc[index][1]:
            if self.parent().change(lambda:rename_bookmark(self.parent().doc.pdf,index,title)):
                self.reload(index)

    def remove(self):
        index=self.selected()
        if index is None:
            return
        count=branch_end(self.toc,index)-index
        question="Remove this bookmark?" if count==1 else f"Remove this bookmark and its {count-1} child bookmark(s)?"
        options=QMessageBox.StandardButton
        if QMessageBox.question(self,"Remove bookmark",question,options.Yes|options.No,options.No)!=options.Yes:
            return
        if self.parent().change(lambda:remove_branch(self.parent().doc.pdf,index)):
            self.reload(max(0,index-1))

