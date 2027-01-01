"""QR codes, and one form filled for every row of a list."""
from unittest.mock import patch
from zipfile import ZipFile
import unittest

import pymupdf as pdf
from PySide6.QtTest import QTest

import codes
import fill_list
from table_export import write_book
from test_easy import LEFT, EasyTests

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def form(rotation=0):
    doc = pdf.open()
    page = doc.new_page()
    page.set_rotation(rotation)
    for n, (name, title, kind) in enumerate((("f1", "Full name", "text"), ("f2", "Phone", "text"), ("addr", "Address", "lines"), ("member", "Member", "check"),
                                             ("city", "City", "choice"), ("pin", "PIN code", "comb"))):
        field = pdf.Widget()
        field.field_name, field.field_label = name, title
        field.rect = pdf.Rect(150, 100+n*60, 300, 118+n*60+(24 if kind == "lines" else 0))
        field.field_type = {"check": pdf.PDF_WIDGET_TYPE_CHECKBOX, "choice": pdf.PDF_WIDGET_TYPE_COMBOBOX}.get(kind, pdf.PDF_WIDGET_TYPE_TEXT)
        field.text_fontsize = 11
        if kind == "check":
            field.rect = pdf.Rect(150, 280, 166, 296)
            field.field_value = "Off"
        elif kind == "choice":
            field.choice_values, field.field_value = ["Jaipur", "New Delhi"], "Jaipur"
        else:
            field.field_value = "old" if name == "f2" else ""
        if kind == "lines":
            field.field_flags = pdf.PDF_TX_FIELD_IS_MULTILINE
        if kind == "comb":
            field.text_maxlen, field.field_flags = 6, pdf.PDF_TX_FIELD_IS_COMB
        page.add_widget(field)
    return doc


TITLES = ["Name", "PHONE", "Address", "member", "City", "Pin Code", "Extra"]
ROWS = [["Asha Verma", "9876543210", "12 Hill Road, Jaipur", "Yes", "new delhi", "302001", "a"],
        ["आशा वर्मा", "", "मकान १२, गली नंबर ५", "no", "Jaipur", "110011", ""],
        ["Asha Verma", "1", "A long address with many words that needs smaller letters to fit into this box", "x", "Paris", "1234567", ""]]


class ListTests(EasyTests):
    # Codes

    def test_codes_say_the_right_thing(self):
        content = codes.content
        self.assertEqual(content("Website", {"Address": "example.com"}), "https://example.com")
        self.assertEqual(content("UPI payment", {"UPI ID": "asha.v@okbank", "Name": "Asha & Co", "Amount": "₹1,250", "Note": ""}), "upi://pay?pa=asha.v@okbank&pn=Asha%20%26%20Co&am=1250.00&cu=INR")
        self.assertEqual(content("Phone number", {"Phone": "+91 98765-43210"}), "tel:+919876543210")
        self.assertEqual(content("Wi-Fi", {"Network": "A;B", "Password": ""}), "WIFI:T:nopass;S:A\\;B;;")
        self.assertEqual(content("E-mail", {"E-mail": "a@b.in", "Subject": "Hi you"}), "mailto:a@b.in?subject=Hi%20you")
        for kind, values in (("UPI payment", {"UPI ID": "asha", "Name": "", "Amount": "", "Note": ""}), ("UPI payment", {"UPI ID": "a.b@upi", "Name": "", "Amount": "-5", "Note": ""}),
                             ("UPI payment", {"UPI ID": "a.b@upi", "Name": "", "Amount": "1.234", "Note": ""}), ("Phone number", {"Phone": "call me"}), ("Barcode", {"Number or text": "नमस्ते"}), ("Text", {"Text": " "})):
            with self.subTest(kind, **values), self.assertRaises(ValueError):
                content(kind, values)
        with self.assertRaises(ValueError):
            codes.picture("x"*5000)

    def test_codes_are_found_on_any_page(self):
        texts = [("https://example.com/a", False), ("नमस्ते दुनिया", False), ("INV-2026-001", True), ("upi://pay?pa=a.b@upi&cu=INR", False)]
        with pdf.open() as doc:
            page = doc.new_page()
            for n, (text, bars) in enumerate(texts):
                x, y = 60+n % 2*260, 80+n//2*300
                page.insert_image((x, y, x+(160 if bars else 90), y+90), stream=codes.picture(text, bars))
            for rotation in (0, 90, 270):
                page.set_rotation(rotation)
                self.assertEqual({text for text, _ in codes.read(page)}, {text for text, _ in texts})
            doc.new_page().insert_text((60, 100), "Only words")
            self.assertEqual(codes.read(doc[1]), [])

    def test_code_is_placed_and_read_in_the_app(self):
        self.open()
        def make(dialog):
            dialog.kind.setCurrentText("UPI payment")
            self.assertFalse(dialog.ok.isEnabled())
            dialog.inputs["UPI payment", "UPI ID"].setText("asha.v@okbank")
            dialog.accept()
            self.assertIn("asha.v@okbank", dialog.note.text())
            return dialog.result()
        with patch.object(codes.CodeDialog, "exec", make):
            self.w.commands["QR code"].click()
        self.assertEqual(self.w.canvas.tool, "Image")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(300, 400))
        page = self.w.doc.page          # An annotation is only valid while its page is held.
        self.assertAlmostEqual(next(page.annots()).rect.width, 100, delta=1)
        self.w.canvas.choose()
        shown = []
        def reading(dialog):
            dialog.reading()
            return dialog.result()
        def see(dialog):
            shown.append(dialog.text())
            self.assertFalse(dialog.open_button.isVisibleTo(dialog))
        with patch.object(codes.CodeDialog, "exec", reading), patch.object(codes.ReadDialog, "exec", see):
            self.w.commands["QR code"].click()
        self.assertEqual(shown, ["upi://pay?pa=asha.v@okbank&cu=INR"])

    # Lists

    def test_reading_lists(self):
        write_book(self.root/"a.xlsx", [("List", [["Name", "", "Name"], ["आशा", "", "007"], ["", "", ""], ["B"]])])
        self.assertEqual(fill_list.read_table(self.root/"a.xlsx"), (["Name", "Name (2)"], [["आशा", "007"], ["B", ""]]))
        for name, raw in (("u.csv", "Name;City\r\nआशा;\"New; Delhi\"\r\n".encode("utf-8-sig")), ("w.csv", "Name\tCity\nआशा\tNew; Delhi\n".encode("utf-16")), ("c.csv", "Name,City\nआशा,New; Delhi\n".encode())):
            (self.root/name).write_bytes(raw)
            self.assertEqual(fill_list.read_table(self.root/name), (["Name", "City"], [["आशा", "New; Delhi"]]))
        (self.root/"bad.xlsx").write_bytes(b"not a workbook")
        (self.root/"old.xls").write_bytes(b"x")
        (self.root/"one.csv").write_text("Name,City\n")
        for name in ("bad.xlsx", "old.xls", "one.csv"):
            with self.subTest(name), self.assertRaises(ValueError):
                fill_list.read_table(self.root/name)

    def test_excel_numbers_look_like_in_excel(self):
        cells = ('<c r="A2" s="0"><v>9876543210</v></c><c r="B2" s="1"><v>46379</v></c><c r="C2" s="2"><v>7</v></c><c r="D2" s="3"><v>1250.5</v></c><c r="E2" t="b"><v>1</v></c>'
                 '<c r="F2" s="4"><v>0.125</v></c><c r="G2" s="0"><v>0.1</v></c><c r="I2" t="s"><v>1</v></c><c r="J2" s="5"><v>46379.75</v></c>')
        parts = {"xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Hid" state="hidden" r:id="r1"/><sheet name="S" r:id="r2"/></sheets></workbook>',
                 "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="worksheets/h.xml"/><Relationship Id="r2" Target="/xl/worksheets/s.xml"/></Relationships>',
                 "xl/sharedStrings.xml": f'<sst xmlns="{MAIN}"><si><t>T</t></si><si><r><t>two </t></r><r><t>parts</t></r><rPh><t>no</t></rPh></si></sst>',
                 "xl/styles.xml": f'<styleSheet xmlns="{MAIN}"><numFmts><numFmt numFmtId="170" formatCode="000"/><numFmt numFmtId="171" formatCode="&quot;₹&quot;#,##0.00"/><numFmt numFmtId="172" formatCode="[$-409]d/mmm/yy h:mm"/></numFmts>'
                                  '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="170"/><xf numFmtId="171"/><xf numFmtId="10"/><xf numFmtId="172"/></cellXfs></styleSheet>',
                 "xl/worksheets/s.xml": f'<worksheet xmlns="{MAIN}"><sheetData><row r="1">'+"".join(f'<c r="{c}1" t="s"><v>0</v></c>' for c in "ABCDEFGHIJ")+f'</row><row r="2">{cells}</row></sheetData></worksheet>'}
        with ZipFile(self.root/"x.xlsx", "w") as book:
            for name, text in parts.items():
                book.writestr(name, text)
        self.assertEqual(fill_list.read_table(self.root/"x.xlsx")[1][0], ["9876543210", "23-12-2026", "007", "1250.50", "Yes", "12.50%", "0.1", "", "two parts", "23-12-2026 18:00"])

    def test_columns_find_their_fields(self):
        with form() as doc:
            known, other = fill_list.fields(doc)
        self.assertEqual((list(known), other), (["f1", "f2", "addr", "member", "city", "pin"], 0))
        self.assertEqual(fill_list.match(known, TITLES), {"f1": 0, "f2": 1, "addr": 2, "member": 3, "city": 4, "pin": 5})

    def test_a_pdf_for_each_row(self):
        for rotation in (0, 90):
            with self.subTest(rotation), form(rotation) as doc:
                columns = {"f1": 0, "f2": 1, "addr": 2, "member": 3, "city": 4, "pin": 5}
                path, count, trouble = fill_list.make(doc.tobytes(), TITLES, ROWS, columns, self.root, "Form", 0, fixed=False)
                files = sorted(path.iterdir())
                self.assertEqual([f.name for f in files], ["Asha Verma (2).pdf", "Asha Verma.pdf", "आशा वर्मा.pdf"])
                found = []
                for file in files:
                    with pdf.open(file) as made:
                        found.append({w.field_name: w.field_value for w in made[0].widgets()})
                        for w in made[0].widgets():
                            if w.field_name == "addr" and "long" in w.field_value:
                                self.assertLess(w.text_fontsize, 11)
                                look = made.xref_stream(int(made.xref_get_key(w.xref, "AP/N")[1].split()[0]))
                                self.assertNotIn(b" 11 Tf", look)
                self.assertEqual(found[1], {"f1": "Asha Verma", "f2": "9876543210", "addr": "12 Hill Road, Jaipur", "member": "Yes", "city": "New Delhi", "pin": "302001"})
                self.assertEqual((found[2]["f1"], found[2]["f2"], found[2]["member"]), ("आशा वर्मा", "", "Off"))
                self.assertEqual([t[:5] for t in trouble], ["Row 4", "Row 4"])
                self.assertIn("Paris", " ".join(trouble))

    def test_everyone_in_one_pdf_cannot_be_changed(self):
        with form() as doc:
            path, _, _ = fill_list.make(doc.tobytes(), TITLES, ROWS[:2]*2, {"f1": 0, "pin": 5}, self.root, "Form", together=True, password="open1234")
        with pdf.open(path) as made:
            self.assertTrue(made.authenticate("open1234"))
            self.assertEqual(len(made), 4)
            self.assertFalse(any(list(page.widgets()) for page in made))
            self.assertIn("Asha Verma", made[2].get_text())
            self.assertGreater(len(made[1].get_text().split()), 1)
        with form() as doc:
            self.assertIsNone(fill_list.make(doc.tobytes(), TITLES, ROWS, {"f1": 0}, self.root, "Stop", tick=lambda n, total: n < 1))
        self.assertFalse([p for p in self.root.iterdir() if "Stop" in p.name or p.name.startswith(".mh")])

    def test_long_words_get_smaller_until_they_fit(self):
        box = pdf.Rect(0, 0, 150, 18)
        self.assertEqual(fill_list.fitting("Short", box, 11, False), 11)
        size = fill_list.fitting("A name that is a bit too long here", box, 11, False)
        self.assertTrue(5 < size < 11 and pdf.get_text_length("A name that is a bit too long here", "helv", size) <= 146)
        self.assertLess(fill_list.fitting("आशा वर्मा और उनका पूरा परिवार जयपुर", box, 11, False), 11)
        self.assertIsNone(fill_list.fitting("word "*60, box, 11, False))

    def test_filling_in_the_app(self):
        form().save(self.root/"form.pdf")
        self.w.open_path(self.root/"form.pdf")
        folder = self.root/"out"
        folder.mkdir()
        def fill(dialog):
            self.assertFalse(dialog.ok.isEnabled())
            dialog.save_empty(self.root/"empty.xlsx")
            titles = [about["label"] for about in dialog.known.values()]
            write_book(self.root/"list.xlsx", [("List", [titles]+[row[:6] for row in ROWS[:2]])])
            dialog.pick(self.root/"list.xlsx")
            self.assertEqual(len(dialog.columns()), 6)
            self.assertEqual(dialog.naming.currentText(), "Full name")
            dialog.accept()
            return dialog.result()
        with patch.object(fill_list.FillDialog, "exec", fill), patch("fill_list.QFileDialog.getExistingDirectory", return_value=str(folder)), patch.object(self.w, "show_export_result") as shown:
            before = self.w.doc.pdf.tobytes(no_new_id=True)
            self.w.commands["Fill from a list"].click()
            self.assertTrue(self.w.doc.pdf.tobytes(no_new_id=True) == before, "Batch changed template")
        self.assertEqual(sorted(p.name for p in shown.call_args[0][0].iterdir()), ["Asha Verma.pdf", "आशा वर्मा.pdf"])
        self.assertEqual(fill_list.read_excel(self.root/"empty.xlsx"), [["Full name", "Phone", "Address", "Member", "City", "PIN code"]])
        self.assertFalse(self.w.doc.dirty, "the open form itself must not change")


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ListTests):
        setattr(ListTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
