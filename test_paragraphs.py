"""Paragraph editing, find and replace, and changing words in scanned pages."""
from unittest.mock import patch
import unittest

import pymupdf as pdf
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

import objects
import paragraphs
from main import application
from operations import recognize
from test_easy import EasyTests
from widgets import LEFT

GEORGIA, BOLD = r"C:\Windows\Fonts\georgia.ttf", r"C:\Windows\Fonts\georgiab.ttf"
STORY = ("This agreement is made between the supplier and the buyer for the delivery of office furniture. The buyer agrees to pay "
         "within 30 days of the invoice date, and the supplier agrees to replace any damaged item without extra cost.")


def story(doc, subset=False, y=140):
    page = doc.new_page()
    writer = pdf.TextWriter(page.rect)
    normal, bold, x = pdf.Font(fontfile=GEORGIA), pdf.Font(fontfile=BOLD), 60
    for word in STORY.split():
        font = bold if word in ("30", "days") else normal
        width = font.text_length(word+" ", 12)
        if x+width > 400:
            x, y = 60, y+17
        writer.append((x, y), word+" ", font=font, fontsize=12)
        x += width
    writer.write_text(page)
    page.insert_text((60, 90), "Supply Agreement 2026", fontname="hebo", fontsize=22)
    page.insert_text((60, 300), "Closing line stays here.", fontsize=12)
    if subset:
        doc.subset_fonts()
    return page


def wait(ready, limit):
    while not ready() and limit > 0:
        QTest.qWait(20)
        limit -= 20


def find(page, text, whole=True):
    return next(i for i in paragraphs.items(page, whole) if text in i["text"])


def dark(page, clip):
    pix = page.get_pixmap(dpi=100, clip=clip, colorspace=pdf.csGRAY)
    return sum(v < 110 for v in pix.samples)


class EngineTests(unittest.TestCase):
    def setUp(self):
        application()
        self.doc = pdf.open()
        self.addCleanup(self.doc.close)

    def test_paragraph_is_found_whole_and_flows_again(self):
        page = story(self.doc)
        item = find(page, "agreement")
        self.assertEqual(item["text"], STORY)
        self.assertEqual(len(item["lines"]), 4)
        rest = page.get_pixmap(clip=(0, 280, 595, 842)).samples
        exact = paragraphs.rewrite(self.doc, page, item, STORY.replace("30 days", "45 working days").replace("office", "office and warehouse"))
        self.assertTrue(exact)
        changed = find(page, "agreement")
        self.assertIn("within 45 working days of the invoice", changed["text"])
        self.assertEqual(len(changed["lines"]), 5)
        self.assertLessEqual(changed["display"].x1, item["display"].x1+1)
        bold = "".join(c["c"] for c in changed["chars"] if "Bold" in c["style"]["font"] and c["c"] != " ")
        self.assertEqual(bold, "45workingdays")
        self.assertEqual(page.get_pixmap(clip=(0, 280, 595, 842)).samples, rest)

    def test_lines_before_the_change_do_not_move(self):
        page = story(self.doc)
        before = page.get_pixmap(dpi=100, clip=(0, 60, 595, 162)).samples
        paragraphs.rewrite(self.doc, page, find(page, "agreement"), STORY.replace("extra cost", "any cost"))
        self.assertEqual(page.get_pixmap(dpi=100, clip=(0, 60, 595, 162)).samples, before)

    def test_text_never_runs_over_what_is_below(self):
        page = story(self.doc)
        with self.assertRaises(paragraphs.NoRoom):
            paragraphs.rewrite(self.doc, page, find(page, "agreement"), STORY*3)
        self.assertEqual(find(page, "agreement")["text"], STORY)

    def test_table_cells_and_lists_stay_separate(self):
        page = self.doc.new_page()
        for r, row in enumerate((("Item", "Code", "Price"), ("Chair", "00123", "4500"))):
            for c, text in enumerate(row):
                page.draw_rect((60+c*110, 300+r*24, 170+c*110, 324+r*24))
                page.insert_text((66+c*110, 316+r*24), text, fontsize=11)
        for n in range(3):
            page.insert_text((60, 500+n*16), f"{n+1}. A list entry that is quite long and nearly fills up the line", fontsize=11)
        found = [i["text"] for i in paragraphs.items(page)]
        for text in ("Item", "Code", "Price", "Chair", "00123", "4500"):
            self.assertIn(text, found)
        self.assertEqual(sum("list entry" in t for t in found), 3)
        paragraphs.rewrite(self.doc, page, find(page, "Code"), "Number")
        self.assertAlmostEqual(find(page, "Number")["display"].x0, 176, delta=.6)
        with self.assertRaises(paragraphs.NoRoom):
            paragraphs.rewrite(self.doc, page, find(page, "00123"), "A code far too long for this small cell")

    def test_centered_text_stays_centered(self):
        page = self.doc.new_page()
        page.insert_textbox((150, 380, 445, 440), "A centered note that is long enough to run over two lines in the middle", fontsize=12, align=1)
        paragraphs.rewrite(self.doc, page, find(page, "centered"), "A short centered notice that is long enough to run over two lines in the middle")
        for line in find(page, "notice")["lines"]:
            self.assertAlmostEqual((line["x0"]+line["x1"])/2, 297.5, delta=1.5)

    def test_rotated_and_cropped_pages(self):
        for turn in (0, 90, 180, 270):
            with self.subTest(turn=turn), pdf.open() as doc:
                page = doc.new_page()
                page.set_cropbox((20, 30, 560, 800))
                page.set_rotation(turn)
                paragraphs.draw(page, [(100, 200, "Upright words", paragraphs.Face(font=pdf.Font(fontfile=GEORGIA)), 18, 0)])
                item = find(page, "Upright")
                self.assertAlmostEqual(item["origin"][0], 100, delta=1)
                self.assertAlmostEqual(item["origin"][1], 200, delta=1)
                paragraphs.rewrite(doc, page, item, "Upright changed words")
                item = find(page, "changed")
                self.assertAlmostEqual(item["origin"][1], 200, delta=1)
                self.assertIn("Georgia", item["font"])
                paragraphs.move(doc, page, item, 30, 20)
                self.assertAlmostEqual(find(page, "changed")["origin"][0], 130, delta=1)
                self.assertEqual(page.rotation, turn)

    def test_missing_letters_and_other_scripts(self):
        page = story(self.doc, subset=True)
        paragraphs.rewrite(self.doc, page, find(page, "Closing"), "Price ₹ 500 – café")
        self.assertIn("₹ 500 – café", page.get_text().replace("\xa0", " "))
        paragraphs.rewrite(self.doc, page, find(page, "500"), "नमस्ते")
        self.assertIn("न", page.get_text())

    def test_scanned_words_change_in_place(self):
        page = story(self.doc)
        image = page.get_pixmap(dpi=200).tobytes("jpg")
        scan = self.doc.new_page()
        scan.insert_image(scan.rect, stream=image)
        self.assertTrue(recognize(scan, "eng"))
        item = find(scan, "supplier and")
        self.assertTrue(item["scan"])
        word = next(w for w in paragraphs.scan_words(item) if w[0] == "supplier")[1]
        left = pdf.Rect(0, word.y0-3, word.x0-4, word.y1+2)
        before = scan.get_pixmap(dpi=100, clip=left).samples
        paragraphs.rewrite(self.doc, scan, item, item["text"].replace("supplier", "maker"))
        self.assertEqual(scan.get_pixmap(dpi=100, clip=left).samples, before)
        text = " ".join(scan.get_text(sort=True).split())
        self.assertIn("maker", text)
        self.assertGreater(dark(scan, word), 20)
        # Reading the page again proves that the picture shows the new word and hides the old one.
        shown = scan.get_pixmap(dpi=200).tobytes("jpg")
        again = self.doc.new_page()
        again.insert_image(again.rect, stream=shown)
        recognize(again, "eng")
        line = find(again, "agreement is made")["text"]
        self.assertIn("between the maker", line)
        self.assertIn("and the buyer", again.get_text(sort=True))
        self.assertNotIn("supplier", line)


class WindowTests(EasyTests):
    """Only the helpers of EasyTests are reused."""
    def story(self):
        path = self.root/"story.pdf"
        with pdf.open() as doc:
            for _ in range(3):
                story(doc)
            doc.save(path)
        self.assertTrue(self.w.open_path(path))
        QTest.qWait(150)
        return path

    def search(self, text):
        self.w.show_replace()
        self.w.find.query.setText(text)
        wait(lambda: not self.w.find.debounce.isActive() and not self.w.find.timer.isActive(), 4000)

    def test_click_places_cursor_and_typing_keeps_paragraph(self):
        self.story()
        self.w.select("Edit")
        item = find(self.w.doc.pdf[0], "agreement")
        c = item["chars"][STORY.index("30 days")]
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(c["x0"]+.5, c["y"]-3))
        editor = self.w.canvas.editor
        self.assertEqual(editor.toPlainText(), STORY)
        self.assertEqual(editor.textCursor().position(), STORY.index("30 days"))
        self.type("about ")
        self.assertIn("within about 30 days of", find(self.w.doc.pdf[0], "agreement")["text"])
        self.w.undo.click()
        self.assertEqual(find(self.w.doc.pdf[0], "agreement")["text"], STORY)

    def test_existing_paragraph_baseline_at_fractional_zoom(self):
        self.story()
        for zoom in (.85, 1.25, 1.75):
            with self.subTest(zoom=zoom):
                self.w.zoom(1, reset=True)
                self.w.zoom(zoom)
                self.assertAlmostEqual(self.w.canvas.scale, 4/3*zoom)
                self.w.select("Edit")
                item = find(self.w.doc.pdf[0], "agreement")
                char = item["chars"][STORY.index("30 days")]
                canvas = self.w.canvas
                QTest.mouseClick(canvas, LEFT, pos=self.at(char["x0"]+.5, char["y"]-3))
                editor = canvas.editor
                self.assertEqual(editor.toPlainText(), STORY)
                positions = set()
                for key in "approximately ":
                    QTest.keyClicks(editor, key)
                    self.app.processEvents()
                    doc = editor.document()
                    block = doc.firstBlock()
                    line = block.layout().lineAt(0)
                    positions.add(editor.y() + doc.documentLayout().blockBoundingRect(block).top()
                                  + line.y() + line.ascent() - editor.verticalScrollBar().value())
                self.assertEqual(len(positions), 1, positions)
                canvas.finish_text()
                self.assertIn("approximately 30 days", find(self.w.doc.pdf[0], "agreement")["text"])
                self.w.undo.click()
                self.assertEqual(find(self.w.doc.pdf[0], "agreement")["text"], STORY)

    def test_typing_continues_on_the_next_line(self):
        self.story()
        words = "This sentence is typed without pressing Enter and must continue on the next line by itself "*2
        self.w.select("Text")
        QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(300, 400))
        editor = self.w.canvas.editor
        QTest.keyClicks(editor, words)
        edge = self.w.canvas.to_widget(0, 595, 400).x()
        self.assertLessEqual(editor.geometry().right(), edge)
        self.assertGreater(editor.document().size().height(), editor.fontMetrics().height()*2)
        self.w.canvas.finish_text()
        self.assertLessEqual(self.items()[0][1].x1, 595)
        self.w.canvas.edit_item(0, self.items()[0])
        QTest.keyClicks(self.w.canvas.editor, words)
        self.w.canvas.finish_text()
        self.assertLessEqual(self.items()[0][1].x1, 595)

    def test_long_string_without_spaces_wraps_too(self):
        self.story()
        for start in ("", "some words then "):
            word = "bhbjhbjknn"*14
            self.w.select("Text")
            QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(120, 450))
            editor = self.w.canvas.editor
            QTest.keyClicks(editor, start+word)
            self.assertLessEqual(editor.geometry().right(), self.w.canvas.to_widget(0, 595, 400).x())
            self.w.canvas.finish_text()
            xref, box, meta, _ = self.items()[-1]
            self.assertLessEqual(box.x1, 595)
            self.assertEqual(meta["text"], start+word)
            shown = "".join(self.w.doc.pdf[0].get_text("text", clip=box+(-2, -2, 2, 2)).split())
            self.assertEqual(shown, (start+word).replace(" ", ""))
            objects.remove(self.w.doc.pdf, self.w.doc.pdf[0], xref)
            self.w.canvas.info.clear()
        self.w.edit_span(0, find(self.w.doc.pdf[0], "Closing"))
        self.w.canvas.editor.setPlainText("Closing "+"abcdefghij"*12)
        self.w.canvas.finish_text()
        joined = "".join(self.w.doc.pdf[0].get_text().split())
        self.assertIn("abcdefghij"*12, joined)

    def test_red_brand_assets(self):
        from widgets import ASSETS
        from PySide6.QtGui import QImage, QIcon
        for name in ("mh-logo.png","mh-logo-inverse.png","red-symbol.png","app.ico"):
            self.assertFalse(QImage(str(ASSETS/name)).isNull(),name)
        self.assertIn("mh-logo",self.w.brand.text())
        self.assertFalse(self.w.logo.pixmap().isNull())
        self.assertTrue(QIcon(str(ASSETS/"app.ico")).pixmap(32,32).toImage().pixelColor(2,2).red()>180)

    def test_mobile_install_code(self):
        import codes
        from main import MOBILE_URL
        from PySide6.QtWidgets import QDialog,QComboBox,QLabel,QPushButton,QApplication
        from widgets import png_bytes
        def inspect(dialog):
            self.assertIn("Mobile",dialog.windowTitle())
            platform = dialog.findChild(QComboBox)
            self.assertIsNotNone(platform)
            qr = dialog.findChild(QLabel,"mobileQr")
            copy = next(b for b in dialog.findChildren(QPushButton) if b.text().strip()=="Copy link")
            android = "https://github.com/harshkumar211008-cyber/MH-PDF-Editor/releases/download/v6.36.5/MH-PDF-Editor-Android.apk"
            self.assertEqual(platform.currentIndex(),0)
            for index,expected in ((0,android),(1,MOBILE_URL),(0,android),(1,MOBILE_URL)):
                platform.setCurrentIndex(index)
                pixels = png_bytes(qr.pixmap().toImage())
                self.assertEqual(codes.read_picture(pdf.Pixmap(pixels))[0][0],expected)
                with patch.object(QApplication,"clipboard") as clipboard:
                    copy.click()
                    clipboard.return_value.setText.assert_called_once_with(expected)
            data = dialog.qr_bytes
            self.assertEqual(codes.read_picture(pdf.Pixmap(data))[0][0],MOBILE_URL)
            self.assertEqual(MOBILE_URL,"https://harshkumar211008-cyber.github.io/MH-PDF-Editor/")
            return 0
        with patch.object(QDialog,"exec",inspect):
            self.w.mobile_app()
        self.assertIn("MH PDF Editor",self.w.brand.text())

    def test_selection_style_shortcuts_and_delete(self):
        self.story()
        w = self.w
        w.edit_span(0,find(w.doc.pdf[0],"Closing"))
        e = w.canvas.editor
        def select(word):
            c = e.textCursor()
            n = e.toPlainText().index(word)
            c.setPosition(n)
            c.setPosition(n+len(word),c.MoveMode.KeepAnchor)
            e.setTextCursor(c)
        select("line")
        for key in [Qt.Key.Key_B,Qt.Key.Key_I,Qt.Key.Key_U]:
            QTest.keyClick(e,key,Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(e.textCursor().charFormat().fontUnderline())
        QTest.keyClick(e,Qt.Key.Key_Z,Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(e,Qt.Key.Key_Y,Qt.KeyboardModifier.ControlModifier)
        select("stays ")
        QTest.keyClick(e,Qt.Key.Key_Delete)
        self.assertTrue(w.canvas.finish_text())
        target=self.root/"formatted.pdf"
        with patch.object(w,"destination",return_value=str(target)):
            self.assertTrue(w.save_as())
        with pdf.open(target) as doc:
            item=find(doc[0],"Closing")
            self.assertEqual(item["text"],"Closing line here.")
            for i,c in enumerate(item["chars"]):
                if c["c"].strip():
                    self.assertEqual(c["style"]["flags"] & 18,18 if 8<=i<12 else 0)
            self.assertTrue(doc[0].get_drawings())
        w.undo.click()
        self.assertIn("stays",w.doc.pdf[0].get_text())

    def test_selection_style_added_text(self):
        self.story()
        w=self.w
        w.select("Text")
        QTest.mouseClick(w.canvas,LEFT,pos=self.at(120,450))
        e=w.canvas.editor
        e.setPlainText("One two three")
        c=e.textCursor()
        c.setPosition(4)
        c.setPosition(7,c.MoveMode.KeepAnchor)
        e.setTextCursor(c)
        w.options.bold.click()
        QTest.keyClick(e,Qt.Key.Key_I,Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(w.canvas.finish_text())
        meta=self.items()[-1][2]
        self.assertFalse(meta["bold"])
        self.assertEqual(meta["rich"],[[4,3,{"bold":True,"italic":True}]])
        with objects.artwork(meta,250,80) as doc:
            spans=doc[0].get_text("dict")["blocks"][0]["lines"][0]["spans"]
            self.assertEqual([s["flags"] & 18 for s in spans],[0,18,0])

    def test_style_replacement_offsets(self):
        import re
        self.open(pages=1)
        doc = self.w.doc.pdf
        objects.add(doc,doc[0],{"kind":"Text","text":"A paid A paid","family":"Helvetica",
                    "size":12,"bold":False,"italic":False,"color":[0,0,0],
                    "rich":[[2,4,{"bold":True}],[9,4,{"italic":True}]]},(60,500,260,520))
        xref,_,meta,_ = self.items()[0]
        choice = {("mark",xref,meta["text"]):{2}}
        self.assertEqual(self.w.find.replace_marks(0,re.compile("paid"),"confirmed",selected=choice),1)
        updated = self.items()[0][2]
        self.assertEqual(updated["text"],"A confirmed A paid")
        self.assertEqual(updated["rich"],[[2,9,{"bold":True}],[14,4,{"italic":True}]])
        self.assertEqual(self.w.find.replace_marks(0,re.compile("confirmed"),""),1)
        self.assertEqual(self.items()[0][2]["rich"],[[5,4,{"italic":True}]])

    def test_one_line_mode_and_bold(self):
        self.story()
        self.w.select("Edit")
        self.w.set_whole(False)
        self.assertGreaterEqual(len(self.w.canvas.spans(0)), 6)
        self.w.set_whole(True)
        self.assertEqual(len(self.w.canvas.spans(0)), 3)
        item = find(self.w.doc.pdf[0], "Closing")
        self.w.edit_span(0, item)
        self.w.canvas.editing["meta"]["bold"] = True
        self.w.canvas.finish_text()
        self.assertIn("Bold", find(self.w.doc.pdf[0], "Closing")["font"])

    def test_preview_selects_occurrences_and_round_trips(self):
        from replace_preview import ReplacePreview
        source = self.story()
        original = source.read_bytes()
        self.search("supplier")
        self.w.find.new.setText("manufacturer")
        before = len(self.w.doc.past)
        def choose(d):
            d.show()
            wait(lambda: not d.timer.isActive(),5000)
            self.assertEqual(d.table.rowCount(),6)
            self.assertIn("supplier",d.table.item(1,2).text())
            self.assertIn("manufacturer",d.table.item(1,3).text())
            d.clear_button.click()
            self.assertFalse(d.apply_button.isEnabled())
            for row in (1,4):
                d.table.setCurrentCell(row,0)
                QTest.keyClick(d.table,Qt.Key.Key_Space)
            self.assertEqual(d.count,2)
            self.assertEqual(len(self.w.doc.past),before)
            d.apply_button.click()
            return d.result()
        with patch.object(ReplacePreview,"exec",choose):
            self.w.find.every.click()
        self.assertEqual(len(self.w.doc.past),before+1)
        left, middle, right = STORY.split("supplier")
        expected = [left+"supplier"+middle+"manufacturer"+right, STORY,
                    left+"manufacturer"+middle+"supplier"+right]
        def contents(doc):
            return [find(page,"agreement")["text"] for page in doc]
        self.assertEqual(contents(self.w.doc.pdf),expected)
        self.w.undo.click()
        self.assertEqual(contents(self.w.doc.pdf),[STORY]*3)
        self.w.redo.click()
        self.assertEqual(contents(self.w.doc.pdf),expected)
        target = self.root/"selected.pdf"
        with patch.object(self.w,"destination",return_value=str(target)):
            self.assertTrue(self.w.save_as())
        with pdf.open(target) as saved:
            self.assertEqual(contents(saved),expected)
        self.assertEqual(source.read_bytes(),original)

    def test_preview_mark_cancel_and_delete(self):
        from replace_preview import ReplacePreview
        self.open(pages=1)
        doc = self.w.doc.pdf
        objects.add(doc,doc[0],{"kind":"Text","text":"A paid B paid C","family":"Helvetica",
                    "size":12,"bold":False,"italic":False,"color":[0,0,0]},(60,500,260,520))
        self.search("paid")
        self.w.find.new.clear()
        before = len(self.w.doc.past)
        def cancel(d):
            d.show()
            wait(lambda: not d.timer.isActive(),4000)
            self.assertEqual(d.table.rowCount(),2)
            self.assertIn("Delete",d.apply_button.text())
            QTest.keyClick(d,Qt.Key.Key_Escape)
            return d.result()
        with patch.object(ReplacePreview,"exec",cancel):
            self.w.find.preview_replace()
        self.assertEqual(len(self.w.doc.past),before)
        def choose(d):
            d.show()
            wait(lambda: not d.timer.isActive(),4000)
            d.clear_button.click()
            d.all_button.click()
            self.assertEqual(d.count,2)
            d.table.item(0,0).setCheckState(Qt.CheckState.Unchecked)
            d.apply_button.click()
            return d.result()
        with patch.object(ReplacePreview,"exec",choose):
            self.w.find.preview_replace()
        self.assertEqual(self.items()[0][2]["text"],"A paid B  C")
        self.w.undo.click()
        self.assertEqual(self.items()[0][2]["text"],"A paid B paid C")

    def test_preview_filters_and_cancel_loading(self):
        from replace_preview import ReplacePreview
        self.open(pages=4,text="orchid Orchid Orchids")
        bar = self.w.find
        bar.case.setChecked(True)
        bar.exact.setChecked(True)
        self.search("Orchid")
        bar.new.setText("Lotus")
        d = ReplacePreview(bar)
        d.reject()
        self.assertFalse(d.timer.isActive())
        self.assertFalse(self.w.doc.dirty)
        def choose(d):
            d.show()
            wait(lambda: not d.timer.isActive(),4000)
            self.assertEqual(d.table.rowCount(),4)
            d.apply_button.click()
            return d.result()
        with patch.object(ReplacePreview,"exec",choose):
            bar.preview_replace()
        for p in self.w.doc.pdf:
            self.assertIn("orchid Lotus Orchids",p.get_text())

    def test_replace_all_is_one_undo_step(self):
        self.story()
        page = self.w.doc.pdf[1]
        objects.add(self.w.doc.pdf, page, {"kind": "Text", "text": "Ask the supplier", "family": "Helvetica", "size": 12,
                                           "bold": False, "italic": False, "color": [0, 0, 0]}, (60, 500, 200, 520))
        self.search("supplier")
        self.assertEqual(len(self.w.find.hits), 7)
        steps = len(self.w.doc.past)
        self.w.find.new.setText("manufacturer")
        self.w.find.replace_all()
        self.assertEqual(len(self.w.doc.past), steps+1)
        text = " ".join(" ".join(p.get_text() for p in self.w.doc.pdf).split())
        self.assertNotIn("supplier", text)
        self.assertEqual(text.count("manufacturer"), 7)
        self.w.undo.click()
        self.assertEqual(" ".join(p.get_text() for p in self.w.doc.pdf).count("supplier"), 7)

    def test_replace_one_moves_to_the_next_match(self):
        self.story()
        self.search("buyer")
        self.assertEqual(len(self.w.find.hits), 6)
        self.w.find.jump(1)
        self.w.find.new.setText("customer")
        self.w.find.replace_one()
        wait(lambda: len(self.w.find.hits) == 5 and self.w.find.current >= 0, 4000)
        self.assertEqual(self.w.doc.pdf[0].get_text().count("customer"), 1)
        self.assertTrue(find(self.w.doc.pdf[0], "agreement")["text"].startswith("This agreement is made between the supplier and the buyer"))
        self.assertEqual(self.w.find.current, 1)

    def test_whole_words_and_case(self):
        self.story()
        self.search("agree")
        self.assertEqual(len(self.w.find.hits), 12)
        self.w.find.exact.setChecked(True)
        QTest.qWait(500)
        self.assertEqual(self.w.find.hits, [])
        self.w.find.exact.setChecked(False)
        self.w.find.case.setChecked(True)
        QTest.qWait(500)
        self.assertEqual(len(self.w.find.hits), 9)

    def test_places_without_room_are_reported(self):
        self.story()
        self.search("furniture")
        self.w.find.new.setText("very "*150)
        errors = []
        self.w.error = lambda e: errors.append(str(e))
        self.w.find.replace_all()
        self.assertIn("space", errors[0])
        self.assertEqual(find(self.w.doc.pdf[0], "agreement")["text"], STORY)

    def test_clicking_a_scan_offers_to_read_it(self):
        path = self.root/"scan.pdf"
        with pdf.open() as doc, pdf.open() as source:
            image = story(source).get_pixmap(dpi=150).tobytes("jpg")
            page = doc.new_page()
            page.insert_image(page.rect, stream=image)
            doc.save(path)
        self.w.open_path(path)
        QTest.qWait(150)
        self.w.select("Edit")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            QTest.mouseClick(self.w.canvas, LEFT, pos=self.at(100, 296))
        item = find(self.w.doc.pdf[0], "Closing")
        self.w.edit_span(0, item)
        editor = self.w.canvas.editor
        editor.setPlainText(item["text"].replace("stays", "waits"))
        self.w.canvas.finish_text()
        self.assertIn("waits", self.w.doc.pdf[0].get_text())


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_"):
        setattr(WindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
