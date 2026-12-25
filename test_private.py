"""Watermarks that can be changed later, and private details removed for good."""
from pathlib import Path
from unittest.mock import patch
import unittest

import pymupdf as pdf
from PySide6.QtCore import Qt

import attachments
import links
import objects
import private
import redaction
import watermark
from operations import page_area
from test_easy import EasyTests

LOGO = (Path(__file__).resolve().parent/"assets"/"mh-logo.png").read_bytes()


def pages(count=2, rotation=0):
    doc = pdf.open()
    for n in range(count):
        page = doc.new_page()
        for i in range(12):
            page.insert_text((60, 90+i*40), f"Line {i} of page {n+1} about the order", fontsize=14)
        page.set_rotation(rotation)
    return doc


def far(a, b):
    """The largest difference between two pictures of a page."""
    return max(abs(x-y) for x, y in zip(a.samples, b.samples))


class PrivateTests(EasyTests):
    # Watermark

    def test_watermark_shows_and_leaves_the_text_alone(self):
        for rotation in (0, 90):
            for settings in ({}, {"text": "गोपनीय"}, {"layout": "Repeated"}, {"layout": "Straight across", "behind": True}, {"text": ""}):
                with self.subTest(settings, rotation=rotation), pages(1, rotation) as doc:
                    words, plain = doc[0].get_text(), doc[0].get_pixmap(dpi=50)
                    watermark.apply(doc, {**watermark.DEFAULT, **settings}, LOGO)
                    self.assertEqual(doc[0].get_text(), words)
                    marked = doc[0].get_pixmap(dpi=50)
                    self.assertGreater(far(plain, marked), 25)
                    self.assertEqual(watermark.saved(doc)["layout"], settings.get("layout", "Diagonal"))
                    self.assertTrue(watermark.remove(doc))
                    self.assertIsNone(watermark.saved(doc))
                    self.assertLess(far(plain, doc[0].get_pixmap(dpi=50)), 12)

    def test_diagonal_rises_to_the_right(self):
        with pdf.open() as doc:
            doc.new_page()
            watermark.apply(doc, {**watermark.DEFAULT, "opacity": 100})
            shade = doc[0].get_pixmap(dpi=36, colorspace=pdf.csGRAY)
            ink = [(x, y) for y in range(shade.height) for x in range(shade.width) if shade.pixel(x, y)[0] < 200]
            left = [y for x, y in ink if x < shade.width*.35]
            right = [y for x, y in ink if x > shade.width*.65]
            self.assertGreater(sum(left)/len(left), sum(right)/len(right)+100)

    def test_watermark_on_some_pages_is_changed_and_removed_after_saving(self):
        pages(3).save(self.root/"three.pdf")
        self.w.open_path(self.root/"three.pdf")
        plain = [page.get_pixmap(dpi=40) for page in self.w.doc.pdf]
        def add(dialog):
            dialog.text.setCurrentText("DRAFT")
            dialog.pages.setText("2-3")
            dialog.accept()
            return dialog.result()
        with patch.object(watermark.WatermarkDialog, "exec", add):
            self.w.commands["Watermark"].click()
        self.assertEqual([far(a, page.get_pixmap(dpi=40)) > 20 for a, page in zip(plain, self.w.doc.pdf)], [False, True, True])
        self.assertTrue(self.w.save())
        self.w.close_session(self.w.current, True)
        self.w.open_path(self.root/"three.pdf")
        def change(dialog):
            self.assertEqual((dialog.text.currentText(), dialog.pages.text()), ("DRAFT", "2-3"))
            dialog.kind.setCurrentIndex(1)
            dialog.pick(str(Path(__file__).resolve().parent/"assets"/"mh-logo.png"))
            dialog.pages.setText("")
            dialog.accept()
            return dialog.result()
        with patch.object(watermark.WatermarkDialog, "exec", change):
            self.w.commands["Watermark"].click()
        self.assertTrue(watermark.saved_picture(self.w.doc.pdf))
        self.assertEqual(watermark.saved(self.w.doc.pdf)["text"], "")
        def drop(dialog):
            dialog.drop()
            return dialog.result()
        with patch.object(watermark.WatermarkDialog, "exec", drop):
            self.w.commands["Watermark"].click()
        for a, page in zip(plain, self.w.doc.pdf):
            self.assertLess(far(a, page.get_pixmap(dpi=40)), 12)

    def test_text_under_a_watermark_can_still_be_edited(self):
        pages(1).save(self.root/"one.pdf")
        self.w.open_path(self.root/"one.pdf")
        self.w.change(lambda: watermark.apply(self.w.doc.pdf, watermark.DEFAULT))
        span = next(s for s in self.w.canvas.spans(0) if "Line 5" in s["text"])
        middle = (span["display"].tl+span["display"].br)/2
        self.assertIs(self.w.canvas.find_span(0, type("P", (), {"x": lambda s: middle.x, "y": lambda s: middle.y})()), span)

    # Private details

    def test_what_counts_as_private(self):
        yes = {"mail me at asha.verma+pdf@example.co.in.": ("E-mail addresses", "asha.verma+pdf@example.co.in"),
               "Call 98765 43210 now": ("Phone numbers", "98765 43210"), "Call +91-9876543210": ("Phone numbers", "+91-9876543210"),
               "Call +44 20 7946 0958": ("Phone numbers", "+44 20 7946 0958"), "Office 0141-2345678": ("Phone numbers", "0141-2345678"),
               "Aadhaar: 2345 6789 0124": ("Aadhaar numbers", "2345 6789 0124"), "PAN ABCDE1234F": ("PAN numbers", "ABCDE1234F"),
               "IFSC SBIN0001234": ("Bank codes (IFSC)", "SBIN0001234"), "Card 4111 1111 1111 1111.": ("Card numbers", "4111 1111 1111 1111")}
        for text, (kind, part) in yes.items():
            with self.subTest(text):
                (found, a, b), = private.matches(text)
                self.assertEqual((found, text[a:b]), (kind, part))
        for text in ("Invoice 123456789012", "Total 1,23,456.00", "Order 4111 1111 1111 1112", "On 12-12-2026 at 10:30", "Serial 1234567890123456", "ISO 19005-2:2011", "Page 12 of 340"):
            with self.subTest(text):
                self.assertEqual(private.matches(text), [])
        self.assertTrue(private.verhoeff("2363") and not private.verhoeff("2364"))
        self.assertEqual([m[0] for m in private.matches("Mr ASHA  verma and Ashalata", ["Asha Verma", "Asha"])], [private.OWN])

    def secret(self):
        doc = pdf.open()
        for rotation in (0, 90):
            page = doc.new_page()
            page.insert_text((60, 100), "Line above stays here")
            page.insert_text((60, 113), "Call 98765 43210 or write to asha@example.com today")
            page.insert_text((60, 126), "Line below stays here")
            page.draw_rect((55, 85, 400, 135), color=(0, 0, 0))
            page.set_rotation(rotation)
        page = doc[0]
        field = pdf.Widget()
        field.field_type, field.field_name, field.rect, field.field_value = pdf.PDF_WIDGET_TYPE_TEXT, "pan", pdf.Rect(60, 330, 200, 350), "ABCDE1234F"
        page.add_widget(field)
        page.add_text_annot((300, 300), "Ask at 91234 56789")
        links.add(doc, 0, [(200, 103, 330, 117)], "mailto:asha@example.com")
        objects.add(doc, doc[0], {"kind": "Text", "text": "Aadhaar 2345 6789 0124", "family": "Helvetica", "size": 12, "bold": False, "italic": False, "color": [0, 0, 0]}, (60, 400, 260, 420))
        doc.set_metadata({"author": "asha@example.com", "title": "Letter"})
        doc.save(self.root/"secret.pdf")
        self.w.open_path(self.root/"secret.pdf")

    def test_details_are_gone_from_the_saved_file(self):
        self.secret()
        def all_of_it(dialog):
            self.assertEqual(sorted(h.where for h in dialog.chosen()), sorted(["", "", "", "", private.FIELD, private.NOTE, private.LINK, private.ABOUT, "added text"]))
            dialog.accept()
            return dialog.result()
        with patch.object(private.PrivateDialog, "exec", all_of_it), patch("private.QMessageBox.information") as told:
            self.w.commands["Private details"].click()
        self.assertIn("9 details deleted", told.call_args[0][2])
        self.assertTrue(self.w.save())
        with pdf.open(self.root/"secret.pdf") as saved:
            self.assertEqual(private.find(saved), [])
            for page in saved:
                text = page.get_text()
                for kept in ("Line above stays here", "Call", "or write to", "today", "Line below stays here"):
                    self.assertIn(kept, text)
                self.assertTrue(page.get_drawings(), "the frame must stay")
            self.assertEqual(saved.metadata["title"], "Letter")
            everything = b"".join((saved.xref_stream(x) or b"")+saved.xref_object(x).encode() for x in range(1, saved.xref_length()))
            for word in (b"43210", b"asha@", b"ABCDE1234F", b"56789", b"6789 0124"):
                self.assertNotIn(word, everything)

    def test_the_right_place_is_hidden_on_turned_and_cropped_pages(self):
        for rotation in (0, 90, 180, 270):
            for crop in (None, (30, 40, 500, 700)):
                with self.subTest(rotation, crop=crop), pdf.open() as doc:
                    page = doc.new_page()
                    page.insert_text((60, 100), "Call 98765 43210 today")
                    page.insert_text((60, 116), "Write tomorrow")
                    if crop:
                        page.set_cropbox(crop)
                    page.set_rotation(rotation)
                    want = page.search_for("98765 43210")[0]
                    hit, = private.find(doc)
                    for a, b in zip(hit.boxes[0], want):
                        self.assertAlmostEqual(a, b, delta=3)
                    private.remove(doc, [hit])
                    self.assertEqual(doc[0].get_text().split(), ["Call", "today", "Write", "tomorrow"])

    def test_deleting_never_moves_the_rest_of_the_line(self):
        for text, target in (("Call 98765 43210 or write to me", "98765 43210"), ("Call 9 or write to me", "9"), ("A (b) \\\\ 98 (c\\\\) or write", "98")):
            for how in ("line", "paragraph", "typed"):
                with self.subTest(text, how=how), pdf.open() as doc:
                    page = doc.new_page()
                    if how == "paragraph":
                        page.insert_htmlbox((60, 90, 500, 200), text)
                    else:
                        page.insert_text((60, 100), text, **({"fontname": "F0", "fontfile": "C:/Windows/Fonts/arial.ttf"} if how == "typed" else {}))
                    before = {w[4]: w[0] for w in page.get_text("words")}
                    page_area(page, "Redact", page.search_for(target)[0]+(.3, 2, -.3, -2), (0, 0, 0), 1)
                    after = {w[4]: w[0] for w in doc[0].get_text("words")}
                    self.assertEqual(set(after), set(before)-set(target.split()))
                    for word, x in after.items():
                        self.assertAlmostEqual(x, before[word], delta=.1)

    def test_taking_commands_apart_and_together(self):
        for data in (b"[(a) -20 (c(d)e)] TJ", b"BT /F1 9 Tf (one) Tj T* <0041> Tj ET", b"[3 2] 0 d", b"BI /W 1 ID [(a)]TJ( EI [(b)] TJ", b"(\\\\) Tj (\\1) Tj (2) Tj"):
            split = redaction.apart(data, {b"F1": 1})
            joined = redaction.together(split)
            shown = lambda d: [redaction.content(p) for m in redaction.RUN.finditer(d) if m["run"] for p in redaction.PART.findall(m["run"]) if p[:1] in b"(<"]
            self.assertEqual(b"".join(shown(split)), b"".join(shown(data)))
            self.assertEqual(b"".join(shown(joined)), b"".join(shown(data)))
        self.assertEqual(redaction.apart(b"/F1 9 Tf q /F2 9 Tf (ab) Tj Q (ab) Tj", {b"F1": 1, b"F2": 2}).count(b"Tj"), 3)

    def test_an_answer_shown_twice_is_emptied_everywhere(self):
        with pdf.open() as doc:
            for _ in range(2):
                field = pdf.Widget()
                field.field_type, field.field_name, field.rect, field.field_value = pdf.PDF_WIDGET_TYPE_TEXT, "pan", pdf.Rect(60, 330, 200, 350), "ABCDE1234F"
                doc.new_page().add_widget(field)
            private.remove(doc, private.find(doc))
            self.assertEqual([w.field_value for page in doc for w in page.widgets()], ["", ""])
            self.assertEqual("".join(page.get_text() for page in doc).strip(), "")

    def test_unticked_details_stay_and_undo_brings_back(self):
        self.secret()
        def some(dialog):
            for n in range(dialog.tree.topLevelItemCount()):
                parent = dialog.tree.topLevelItem(n)
                if not parent.text(0).startswith("Phone"):
                    parent.setCheckState(0, Qt.CheckState.Unchecked)
            self.assertEqual({h.kind for h in dialog.chosen()}, {"Phone numbers"})
            dialog.own.setText("order, Line below")
            dialog.search()
            self.assertEqual({h.kind for h in dialog.chosen()}, {"Phone numbers", private.OWN})
            dialog.accept()
            return dialog.result()
        with patch.object(private.PrivateDialog, "exec", some), patch("private.QMessageBox.information"):
            self.w.commands["Private details"].click()
        text = self.w.doc.pdf[0].get_text()
        self.assertNotIn("98765", text)
        self.assertNotIn("Line below", text)
        self.assertIn("asha@example.com", text)
        self.w.undo.click()
        self.assertIn("98765 43210", self.w.doc.pdf[0].get_text())

    def test_scan_loses_its_pixels_too(self):
        with pdf.open() as plain, pdf.open() as doc:
            plain.new_page().insert_text((60, 100), "Call 98765 43210 today", fontsize=20)
            page = doc.new_page()
            page.insert_image(page.rect, pixmap=plain[0].get_pixmap(dpi=150))
            from operations import recognize
            recognize(page, "eng")
            page = doc[0]
            hits = private.find(doc)
            self.assertEqual([h.text for h in hits], ["98765 43210"])
            box = hits[0].boxes[0]
            private.remove(doc, hits)
            self.assertEqual(private.find(doc), [])
            picture = pdf.Pixmap(doc, doc[0].get_images()[0][0])
            zoom = picture.width/595
            inside = [picture.pixel(int(x*zoom), int(y*zoom))[:3] for x in range(int(box.x0)+3, int(box.x1)-3, 2) for y in range(int(box.y0)+3, int(box.y1)-3, 2)]
            self.assertEqual(len(set(inside)), 1, "the numbers must be gone from the picture itself")

    def with_files(self, personal=False):
        path = self.root / "with files.pdf"
        with pdf.open() as doc:
            page = doc.new_page()
            page.insert_text((60, 100), "Call 98765 43210 today" if personal else "Public report")
            attachments.add(doc, "note.txt", b"hidden@example.org")
            attachments.add(doc, "table.csv", b"private-table-data")
            page.add_file_annot((70, 250), b"private-paperclip-data", "person@example.org")
            doc.save(path)
        self.assertTrue(self.w.open_path(path))
        return path

    def file_data(self):
        doc = self.w.doc.pdf
        return {f.name: attachments.content(doc, f) for f in attachments.listed(doc)}

    def choose_files(self, dialog):
        self.assertIn("3 attached files", dialog.remove_files.accessibleDescription())
        self.assertIn("not searched", dialog.remove_files.accessibleDescription())
        self.assertFalse(dialog.remove_files.isChecked())
        dialog.remove_files.click()
        self.assertTrue(dialog.ok.isEnabled())
        dialog.ok.click()
        return dialog.result()

    def test_files_only_removed_from_saved_copy(self):
        path = self.with_files()
        with patch.object(private.PrivateDialog, "exec", lambda dialog: self.choose_files(dialog)), patch("private.QMessageBox.information") as told:
            self.w.hide_private()
        self.assertIn("3 attached files removed", told.call_args.args[2])
        self.assertEqual(self.file_data(), {})
        self.assertTrue(self.w.save())
        with pdf.open(path) as saved:
            self.assertFalse(attachments.listed(saved))
            streams = b"".join(saved.xref_stream(x) or b"" for x in range(1, saved.xref_length()))
            for marker in (b"hidden@example.org", b"private-table-data", b"private-paperclip-data"):
                self.assertNotIn(marker, streams)
            self.assertIn("Public report", saved[0].get_text())

    def test_files_only_cancel_and_no_automatic_removal(self):
        self.with_files()
        before = self.file_data()
        def cancel(dialog):
            self.assertFalse(dialog.chosen())
            self.assertFalse(dialog.ok.isEnabled())
            dialog.remove_files.click()
            dialog.search()
            self.assertTrue(dialog.remove_files.isChecked())
            return 0
        with patch.object(private.PrivateDialog, "exec", cancel):
            self.w.hide_private()
        self.assertEqual(self.file_data(), before)
        self.assertFalse(self.w.doc.dirty)

    def test_hide_details_keeps_files_by_default(self):
        self.with_files(True)
        before = self.file_data()
        with patch.object(private.PrivateDialog, "exec", return_value=1), patch("private.QMessageBox.information") as told:
            self.w.hide_private()
        self.assertNotIn("98765", self.w.doc.pdf[0].get_text())
        self.assertIn("not searched", told.call_args.args[2])
        self.assertEqual(self.file_data(), before)

    def test_one_undo_restores_files_and_details(self):
        self.with_files(True)
        before = self.file_data()
        with patch.object(private.PrivateDialog, "exec", lambda dialog: self.choose_files(dialog)), patch("private.QMessageBox.information"):
            self.w.hide_private()
        self.assertEqual(self.file_data(), {})
        self.assertNotIn("98765", self.w.doc.pdf[0].get_text())
        self.w.undo.click()
        self.assertEqual(self.file_data(), before)
        self.assertIn("98765", self.w.doc.pdf[0].get_text())
        self.assertFalse(self.w.doc.dirty)

    def test_second_reference_prevents_false_success(self):
        self.with_files()
        doc = self.w.doc.pdf
        stream = next(i for i in range(1, doc.xref_length()) if doc.xref_stream(i) == b"hidden@example.org")
        doc.xref_set_key(doc.pdf_catalog(), "AF", f"[<</Type/Filespec/F(note.txt)/EF<</F {stream} 0 R>>>>]")
        before = self.file_data()
        with patch.object(private.PrivateDialog, "exec", lambda dialog: self.choose_files(dialog)), \
                patch.object(self.w, "error") as error, patch("private.QMessageBox.information") as success:
            self.w.hide_private()
        success.assert_not_called()
        self.assertIn("could not be removed", str(error.call_args.args[0]))
        self.assertEqual(self.file_data(), before)

    def test_partial_file_removal_rolls_back(self):
        self.with_files()
        before = self.file_data()
        original = attachments.remove
        def leave_clip(doc, item):
            if item.page is None:
                original(doc, item)
        with patch.object(private.PrivateDialog, "exec", lambda dialog: self.choose_files(dialog)), patch.object(self.w, "error") as error, \
                patch.object(attachments, "remove", side_effect=leave_clip):
            self.w.hide_private()
        error.assert_called_once()
        self.assertEqual(self.file_data(), before)
        self.assertFalse(self.w.doc.dirty)

    def test_scan_without_words_gives_a_warning(self):
        with pdf.open() as doc:
            page = doc.new_page()
            page.insert_image(page.rect, stream=LOGO)
            doc.save(self.root/"picture.pdf")
        self.w.open_path(self.root/"picture.pdf")
        dialog = private.PrivateDialog(self.w)
        self.assertIn("Recognize text", dialog.note.text())
        self.assertFalse(dialog.ok.isEnabled())
        dialog.deleteLater()


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(PrivateTests):
        setattr(PrivateTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
