"""Check table detection, safe workbook content and atomic publishing."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from xml.etree import ElementTree as xml
import unittest
import pymupdf as pdf
from document import Document
from table_export import MAIN


def table_page(doc,identifier):
    page=doc.new_page(width=595,height=842)
    for x in (40,280,390,540):
        page.draw_line((x,80),(x,200))
    for y in (80,120,160,200):
        page.draw_line((40,y),(540,y))
    values=[["Item","Code","Value"],[identifier,"00123","=2+2"],["Total","","2500"]]
    for row,cells in enumerate(values):
        for col,text in enumerate(cells):
            page.insert_text(((48,288,398)[col],105+40*row),text,fontsize=11)
    return page


class TableExportTests(unittest.TestCase):
    def test_detect_tables_preserve_page_order_and_literal_cells(self):
        doc=pdf.open()
        table_page(doc,"First")
        doc.new_page()
        table_page(doc,"Second")
        model=Document(doc)
        with TemporaryDirectory() as folder:
            result=model.export(folder,"expenses",[2,0],"xlsx")
            with ZipFile(result/"expenses.xlsx") as workbook:
                self.assertIsNone(workbook.testzip())
                book=xml.fromstring(workbook.read("xl/workbook.xml"))
                sheets=book.findall(f"{{{MAIN}}}sheets/{{{MAIN}}}sheet")
                self.assertEqual([s.attrib["name"] for s in sheets],["Page 3 Table 1","Page 1 Table 1"])
                first=xml.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
                cells=first.findall(f".//{{{MAIN}}}c")
                values={c.attrib["r"]:"".join(c.itertext()) for c in cells}
                self.assertEqual(values["A2"],"Second")
                self.assertEqual(values["B2"],"00123")
                self.assertEqual(values["C2"],"=2+2")
                self.assertFalse(first.findall(f".//{{{MAIN}}}f"))
                self.assertTrue(all(c.attrib["t"]=="inlineStr" for c in cells))
        doc.close()

    def test_cancel_or_empty_table_does_not_publish_partial_workbook(self):
        doc=pdf.open()
        table_page(doc,"Sample")
        doc.new_page()
        model=Document(doc)
        with TemporaryDirectory() as folder:
            result=model.export(folder,"cancelled",[0,1],"xlsx",progress=lambda i,total:i<1)
            self.assertIsNone(result)
            self.assertEqual(list(Path(folder).iterdir()),[])
            with self.assertRaisesRegex(ValueError,"No tables"):
                model.export(folder,"empty",[1],"xlsx")
            self.assertEqual(list(Path(folder).iterdir()),[])
        doc.close()

    def test_existing_export_is_preserved(self):
        doc=pdf.open()
        table_page(doc,"Sample")
        model=Document(doc)
        with TemporaryDirectory() as folder:
            original=Path(folder)/"report - XLSX"
            original.mkdir()
            (original/"keep.txt").write_text("Keep this file")
            result=model.export(folder,"report",[0],"xlsx")
            self.assertEqual(result.name,"report - XLSX (2)")
            self.assertEqual((original/"keep.txt").read_text(),"Keep this file")
        doc.close()


if __name__=="__main__":
    unittest.main(verbosity=2)

