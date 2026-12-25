"""Bookmark destination preservation, hierarchy and undo checks."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import pymupdf as pdf
from PySide6.QtCore import Qt,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QLineEdit
from main import application,Window
from bookmark_tools import rename_bookmark,remove_branch,BookmarkDialog


def sample():
    document=pdf.open()
    for _ in range(3):
        document.new_page()
    document.set_toc([
        [1,"Chapter one",1],
        [2,"Nested A",2,{"kind":pdf.LINK_GOTO,"page":1,"to":pdf.Point(20,175),"zoom":1.25}],
        [3,"Deep note",3],
        [2,"Nested B",3],
        [1,"Chapter two",2],
        [1,"Example website",-1,{"kind":pdf.LINK_URI,"uri":"https://example.com"}],
    ])
    return document


class BookmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=application()
        cls.app.setProperty("testMode",True)

    def test_rename_preserves_internal_and_external_destinations(self):
        with sample() as document:
            before=document.get_toc(False)
            rename_bookmark(document,1,"Renamed section")
            rename_bookmark(document,5,"External reference")
            after=document.get_toc(False)
            self.assertEqual(after[1][1],"Renamed section")
            self.assertEqual(after[5][1],"External reference")
            for old,new in zip(before,after):
                self.assertEqual(old[0],new[0])
                self.assertEqual(old[2],new[2])
                for key in ("kind","page","to","zoom","uri"):
                    self.assertEqual(old[3].get(key),new[3].get(key))
            with TemporaryDirectory() as folder:
                path=Path(folder)/"outlines.pdf"
                document.save(path)
                with pdf.open(path) as saved:
                    self.assertEqual(saved.get_toc(False)[5][3]["uri"],"https://example.com")

    def test_remove_branch_and_undo(self):
        window=Window()
        window.start(sample(),"Chapters.pdf")
        original=window.doc.pdf.get_toc()
        self.assertTrue(window.change(lambda:remove_branch(window.doc.pdf,1)))
        self.assertEqual([row[1] for row in window.doc.pdf.get_toc()],
                         ["Chapter one","Nested B","Chapter two","Example website"])
        window.travel()
        self.assertEqual(window.doc.pdf.get_toc(),original)
        window.doc.saved=window.doc.rev
        window.close()

    def test_tree_dialog_rename_and_navigation(self):
        window=Window()
        window.start(sample(),"Chapters.pdf")
        dialog=BookmarkDialog(window)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        first=dialog.tree.topLevelItem(0)
        self.assertEqual(first.childCount(),2)
        dialog.tree.setCurrentItem(first.child(0))
        def rename():
            modal=QApplication.activeModalWidget()
            modal.findChild(QLineEdit).setText("Updated section")
            modal.accept()
        QTimer.singleShot(50,rename)
        dialog.rename()
        self.assertEqual(window.doc.pdf.get_toc()[1][1],"Updated section")
        dialog.jump()
        self.assertEqual(window.doc.index,1)
        window.doc.saved=window.doc.rev
        window.close()


if __name__=="__main__":
    unittest.main(verbosity=2)

