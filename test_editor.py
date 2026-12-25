"""Integration tests. Run with a Windows Python environment and the project requirements."""
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

import pymupdf as pdf
import objects
from PySide6.QtCore import Qt,QPoint,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from main import Window,application
from widgets import LEFT,ProtectDialog,ExportDialog
from document import Document,open_pdf,write_copy,draw,write_text,segments,page_range
from selfcheck import check


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def test_self_check(self):
        check(self.app,Window())

    def test_rotated_text_and_drawing(self):
        for angle in [0,90,180,270]:
            with pdf.open() as doc:
                page = doc.new_page()
                page.set_rotation(angle)
                write_text(page,(55,90),None,"Position",18,"Times",True,True,(0,0,0))
                span = next(segments(page))
                self.assertAlmostEqual(span["display"].x0,55,delta=2)
                self.assertAlmostEqual(span["display"].y0,90,delta=6)
                write_text(page,None,span,"Revised",18,"Times",True,True,(0,0,0))
                self.assertEqual(page.get_text().strip(),"Revised")
                self.assertAlmostEqual(next(segments(page))["display"].x0,55,delta=2)
                draw(page,"Highlight",[(30,50),(85,70)],(1,.8,.1),2)
                pix=page.get_pixmap()
                self.assertLess(pix.pixel(55,60)[2],190)
                self.assertEqual(pix.pixel(90,50),(255,255,255))

    def test_history_and_rollback(self):
        doc = pdf.open()
        doc.new_page()
        model = Document(doc)
        def interrupted():
            model.pdf.new_page()
            raise RuntimeError("cancel")
        with self.assertRaises(RuntimeError):
            model.change(interrupted)
        self.assertEqual(len(model.pdf),1)
        self.assertFalse(model.dirty)
        model.change(model.insert_blank)
        model.travel()
        self.assertFalse(model.dirty)
        model.travel(True)
        self.assertEqual(len(model.pdf),2)
        model.saved=model.rev
        model.travel()
        model.change(model.duplicate)
        self.assertTrue(model.dirty)
        self.assertFalse(model.future)

    def test_pages(self):
        self.assertEqual(page_range("3, 1-2, 2",3),[2,0,1])
        for spec in ["0","1-5","2-1","1,","a"]:
            with self.assertRaises(ValueError):
                page_range(spec,3)

    def test_redaction_protection(self):
        doc=pdf.open()
        p=doc.new_page()
        p.insert_text((60,90),"Original")
        p.add_redact_annot((20,20,100,30))
        with self.assertRaises(ValueError):
            write_text(p,None,next(segments(p)),"New",12,"Helvetica",False,False,(0,0,0))
        self.assertIn("Original",p.get_text())

    def test_click_edit_undo_and_drag(self):
        w = Window()
        w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        w.show()
        w.blank()
        QTest.qWait(180)
        def at(x,y):
            return w.canvas.to_widget(0,x,y).toPoint()
        def write(value):
            self.assertIsNotNone(w.canvas.editor)
            w.canvas.editor.selectAll()
            QTest.keyClicks(w.canvas.editor,value)
            QTest.keyClick(w.canvas.editor,Qt.Key.Key_Escape)
            self.assertIsNone(w.canvas.editor)
        w.doc.change(lambda:w.doc.page.insert_text((60,90),"Working text",fontsize=14))
        w.sync()
        QTest.mouseClick(w.tools["Edit"],LEFT)
        QTest.mouseClick(w.canvas,LEFT,pos=at(75,87))
        write("Updated")
        self.assertIn("Updated",w.doc.page.get_text())
        self.assertNotIn("Working",w.doc.page.get_text())
        QTest.mouseClick(w.undo,LEFT)
        self.assertIn("Working text",w.doc.page.get_text())
        for row,mode in enumerate(("Draw","Box","Highlight","Line","Whiteout","Arrow","Oval")):
            y=130+row*50
            QTest.mouseClick(w.tools[mode],LEFT)
            QTest.mousePress(w.canvas,LEFT,pos=at(80,y))
            QTest.mouseMove(w.canvas,at(150,y+15))
            QTest.mouseRelease(w.canvas,LEFT,pos=at(180,y+30))
        kinds=[item[3] for item in objects.listing(w.doc.pdf,w.doc.page)]
        self.assertEqual(kinds[::-1],["Draw","Box","Highlight","Line","Whiteout","Arrow","Oval"])
        w.doc.saved=w.doc.rev
        w.close()

    def test_encrypted_history_split(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"locked.pdf"
            pw="local-test-123"
            with pdf.open() as original:
                for i in (1,2,3):
                    original.new_page().insert_text((50,70),f"Page {i}")
                write_copy(original,path,pw)
            with self.assertRaises(ValueError):
                open_pdf(path,"wrong")
            doc=Document(open_pdf(path,pw),password=pw)
            doc.change(doc.duplicate)
            doc.travel()
            result=doc.export(root,"split",[2,0,1],"pdf",2)
            files=sorted(result.glob("*.pdf"))
            self.assertEqual(len(files),2)
            for part,expected in zip(files, [["Page 3","Page 1"],["Page 2"]]):
                with self.assertRaises(ValueError):
                    open_pdf(part)
                with open_pdf(part,pw) as unlocked:
                    self.assertEqual([p.get_text().strip() for p in unlocked],expected)
            with self.assertRaises(ValueError):
                write_copy(doc.pdf,path," ")
            with open_pdf(path,pw) as check:
                self.assertEqual(len(check),3)

    def test_exports_and_cancellation(self):
        with TemporaryDirectory() as root:
            doc=Document(pdf.open())
            for i in (1,2,3):
                doc.pdf.new_page(width=210,height=300).insert_text((20,60),f"Page {i}")
            doc.pdf[1].set_rotation(90)
            cancelled=doc.export(root,"image",[0,1],"png",progress=lambda i,n:i==0)
            self.assertIsNone(cancelled)
            self.assertFalse(list(Path(root).iterdir()))
            for kind in ("png","jpg"):
                result=doc.export(root,"image",[1],kind,dpi=72)
                pix=pdf.Pixmap(str(next(result.iterdir())))
                self.assertEqual((pix.width,pix.height),(300,210))
            first=doc.export(root,"text",[2,0],"txt")
            second=doc.export(root,"text",[1],"txt")
            self.assertNotEqual(first,second)
            self.assertEqual(next(first.iterdir()).read_text().split(),["Page","3","Page","1"])

    def test_dialog_validation(self):
        w=Window()
        w.blank()
        d=ProtectDialog(w)
        self.assertFalse(d.ok.isEnabled())
        d.password.setText("for-testing")
        d.confirm.setText("different")
        self.assertFalse(d.ok.isEnabled())
        d.confirm.setText(d.password.text())
        self.assertTrue(d.ok.isEnabled())
        e=ExportDialog(w,True)
        self.assertEqual(e.kind,"pdf")
        e.range.setText("2-4")
        self.assertFalse(e.ok.isEnabled())
        e.range.setText("1")
        e.format.setCurrentIndex(e.format.findData("jpg"))
        self.assertTrue(e.ok.isEnabled())
        self.assertEqual(e.kind,"jpg")
        w.doc.saved=0
        w.close()

    def test_open_encrypted(self):
        with TemporaryDirectory() as root:
            path=Path(root)/"private.pdf"
            doc=pdf.open()
            doc.new_page()
            doc.save(path,encryption=pdf.PDF_ENCRYPT_AES_256,user_pw="sample")
            with self.assertRaises(ValueError):
                open_pdf(path)


if __name__=="__main__":
    unittest.main(verbosity=2)

