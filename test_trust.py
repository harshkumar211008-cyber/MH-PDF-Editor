"""Certificate signatures and comparing two PDFs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import pymupdf as pdf
from PySide6.QtWidgets import QMessageBox

import certificates
import compare
import paragraphs
import trust
from test_easy import EasyTests
from test_paragraphs import find, story


def simple(text="Agreement text", pages=1):
    doc = pdf.open()
    for n in range(pages):
        doc.new_page().insert_text((60, 90), f"{text} {n+1}", fontsize=16)
    return doc


class SigningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.root = Path(cls.folder.name)
        cls.file = certificates.create(cls.root/"asha.pfx", "Asha Rao", "secret12", organization="Rao Traders")
        cls.signer = certificates.from_file(cls.file, "secret12")

    def test_sign_check_and_detect_changes(self):
        doc = simple()
        signed = certificates.sign(doc.tobytes(), self.signer, 0, certificates.place(doc[0], "Bottom right"), "I approve", "Delhi")
        result = certificates.check(signed)[0]
        self.assertEqual((result["name"], certificates.final_status(result), result["whole"]), ("Asha Rao", "good", True))
        self.assertFalse(result["trusted"])
        self.assertIn("themselves", " ".join(certificates.explain(result)[1]))
        path = self.root/"changed.pdf"
        path.write_bytes(signed)
        with pdf.open(path) as edited:
            edited[0].insert_text((60, 300), "added later")
            edited.saveIncr()
        self.assertEqual(certificates.final_status(certificates.check(path.read_bytes())[0]), "changed")
        damaged = bytearray(signed)
        damaged[damaged.find(b"stream")+12] ^= 1
        self.assertEqual(certificates.final_status(certificates.check(bytes(damaged))[0]), "broken")

    def test_compare_signed_original_keeps_signature_out_of_report(self):
        with simple() as doc:
            plain = doc.tobytes()
            signed = certificates.sign(plain, self.signer, 0, certificates.place(doc[0], "Bottom right"))
        source = self.root/"signed-comparison.pdf"
        source.write_bytes(signed)
        with pdf.open("pdf", plain) as old, pdf.open(source) as new:
            result = compare.compare(old, new)
            self.assertEqual(result["changed"], [(0,0)])
            self.assertTrue(result["looks"][0,0])
            report = compare.report(old, new, "Draft", "Signed", result)
            self.assertFalse(new.is_dirty)
        self.assertEqual(certificates.check(report), [])
        with pdf.open("pdf", report) as out:
            self.assertFalse(any(list(page.widgets()) for page in out))
        original = source.read_bytes()
        self.assertEqual(original, signed)
        signature, = certificates.check(original)
        self.assertTrue(signature["whole"])
        self.assertEqual(certificates.final_status(signature), "good")

    def test_second_signature_keeps_the_first(self):
        doc = simple()
        first = certificates.sign(doc.tobytes(), self.signer)
        second = certificates.sign(first, self.signer, 0, certificates.place(doc[0], "Top left"))
        self.assertTrue(second.startswith(first))
        self.assertEqual([certificates.final_status(i) for i in certificates.check(second)], ["good", "good"])

    def test_final_signature_blocks_another(self):
        final = certificates.sign(simple().tobytes(), self.signer, final=True)
        self.assertEqual(certificates.final_status(certificates.check(final)[0]), "good")
        with self.assertRaisesRegex(ValueError, "earlier signature"):
            certificates.sign(final, self.signer)

    def test_locked_file_stays_locked(self):
        for method in (pdf.PDF_ENCRYPT_AES_256, pdf.PDF_ENCRYPT_AES_128):
            data = simple().tobytes(encryption=method, user_pw="open me", owner_pw="open me")
            signed = certificates.sign(data, self.signer, 0, pdf.Rect(60, 600, 250, 660), password="open me")
            self.assertEqual(certificates.final_status(certificates.check(signed, "open me")[0]), "good")
            with pdf.open(stream=signed) as doc:
                self.assertTrue(doc.needs_pass)
                self.assertTrue(doc.authenticate("open me"))
                self.assertIn("Agreement", doc[0].get_text())

    def test_visible_signature_lands_in_its_box(self):
        for turn in (0, 90, 180, 270):
            with self.subTest(turn=turn):
                doc = simple()
                doc[0].set_cropbox((20, 30, 560, 800))
                doc[0].set_rotation(turn)
                doc = pdf.open("pdf", doc.tobytes())
                box = certificates.place(doc[0], "Bottom right")
                signed = pdf.open("pdf", certificates.sign(doc.tobytes(), self.signer, 0, box))
                pix = signed[0].get_pixmap()
                x, y = int(box.x0+4), int((box.y0+box.y1)/2)
                self.assertLess(pix.pixel(x, y)[0], 40)       # The green bar is on the left when upright.
                self.assertEqual(pix.pixel(int(box.x0-6), y), (255, 255, 255))

    def test_wrong_password_and_other_files(self):
        with self.assertRaisesRegex(ValueError, "password is wrong"):
            certificates.from_file(self.file, "nope")
        with self.assertRaises(ValueError):
            certificates.create(self.root/"x.pfx", "", "secret12")
        self.assertEqual(certificates.check(simple().tobytes()), [])

    def test_key_that_stays_inside_windows(self):
        cert = self.signer.signing_cert
        signer = certificates.windows_signer(dict(chain=[cert], key=3072, thumbprint="none"), ("-TestFile", str(self.file), "-TestPassword", "secret12"))
        self.assertEqual(certificates.final_status(certificates.check(certificates.sign(simple().tobytes(), signer))[0]), "good")
        self.assertIsInstance(certificates.windows_list(), list)


class CompareTests(unittest.TestCase):
    def test_finds_words_pictures_and_new_pages(self):
        old = pdf.open()
        for _ in range(3):
            story(old)
        new = pdf.open("pdf", old.tobytes())
        item = find(new[1], "agreement")
        paragraphs.rewrite(new, new[1], item, item["text"].replace("30 days", "45 days"))
        new[1].draw_rect((260, 440, 400, 500), fill=(.9, .2, .2))
        new.new_page(1).insert_text((60, 90), "A brand new page", fontsize=16)
        result = compare.compare(old, new)
        self.assertEqual(result["pairs"], [(0, 0), (None, 1), (1, 2), (2, 3)])
        self.assertEqual(result["changed"], [(None, 1), (1, 2)])
        self.assertEqual(result["count"], {"removed": 0, "added": 1, "changed": 1})
        self.assertEqual(len(result["marks"]["old"][1]), 1)
        self.assertTrue(result["looks"][1, 2][0].intersects((260, 440, 400, 500)))
        with pdf.open("pdf", compare.report(old, new, "old.pdf", "new.pdf", result)) as report:
            self.assertEqual(len(report), 3)
            self.assertIn("1 changed passage", report[0].get_text().replace("\xa0", " "))
            self.assertIn("45", report[2].get_text())

    def test_same_files_and_text_moved_to_the_next_page(self):
        doc = simple(pages=4)
        self.assertEqual(compare.compare(doc, pdf.open("pdf", doc.tobytes()))["changed"], [])
        lines = [f"line{n} apple{n*7} pear{n*3}" for n in range(60)]
        old, new = pdf.open(), pdf.open()
        for target, split in ((old, 30), (new, 28)):
            for part in (lines[:split], lines[split:]):
                page = target.new_page()
                for y, text in enumerate(part):
                    page.insert_text((60, 60+y*16), text)
        self.assertEqual(sum(compare.compare(old, new)["count"].values()), 0)

    def test_inserted_and_removed_image_only_pages(self):
        def scans(numbers):
            doc = pdf.open()
            for x in numbers:
                with pdf.open() as source:
                    page = source.new_page(width=240, height=140)
                    page.draw_rect((x,30,x+15,80),fill=(.2,.4,.6))
                    dest = doc.new_page(width=240,height=140)
                    dest.insert_image(dest.rect,pixmap=page.get_pixmap())
            return doc
        with scans([10,50,80]) as old, scans([10,120,50,80]) as new:
            self.assertEqual(compare.compare(old,new)["changed"],[(None,1)])
            self.assertEqual(compare.compare(new,old)["changed"],[(1,None)])

    def test_word_color_and_movement_are_visible_differences(self):
        def sample(x,color):
            doc = pdf.open()
            page = doc.new_page()
            page.insert_text((x,100),"Sample",fontsize=20,color=color)
            return doc
        with sample(40,(0,0,0)) as old, sample(40,(1,0,0)) as red, sample(120,(0,0,0)) as moved:
            for new in (red,moved):
                result = compare.compare(old,new)
                self.assertTrue(result["looks"][0,0])
                self.assertEqual(sum(result["count"].values()),0)

    def test_rotated_link_changes_paginate_without_live_links(self):
        def linked(start, stop, category):
            with pdf.open() as doc:
                page = doc.new_page(width=340,height=540)
                page.set_rotation(90)
                for i in range(start,stop):
                    page.insert_link(dict(kind=pdf.LINK_URI,
                        uri=f"https://example.org/{category}/{i}", **{"from":pdf.Rect(20,25+i*32,180,45+i*32)}))
                return pdf.open("pdf",doc.tobytes())
        with linked(0,8,"old") as old, linked(1,9,"new") as new:
            self.assertEqual(compare.compare(old,old)["changed"],[])
            result = compare.compare(old,new)
            self.assertEqual(len(result["links"][0,0]),9)
            self.assertEqual(result["changed"],[(0,0)])
            with pdf.open("pdf",compare.report(old,new,"a","b",result)) as report:
                self.assertEqual(len(report),4)
                summary = report[0].get_text().replace("\xa0"," ")
                self.assertIn("9 link changes",summary)
                details = " ".join(report[n].get_text() for n in (2,3))
                for word in ("Added","Changed","Removed","https://example.org/old/0","https://example.org/new/8"):
                    self.assertIn(word,details)
                self.assertFalse(any(page.get_links() for page in report))

    def test_long_link_does_not_hide_middle_changes(self):
        def sample(value):
            with simple() as doc:
                url = "https://example.org/" + "a"*1200 + value + "b"*1200
                doc[0].insert_link({"kind":pdf.LINK_URI, "from":pdf.Rect(50,75,160,96), "uri":url})
                return pdf.open("pdf",doc.tobytes())
        with sample("FIRST") as old, sample("SECOND") as new:
            result = compare.compare(old,new)
            with pdf.open("pdf",compare.report(old,new,"a","b",result)) as report:
                text = "".join("".join(page.get_text().split()) for page in report)
                self.assertIn("FIRST",text)
                self.assertIn("SECOND",text)
                self.assertIn("(continued)",text)
                self.assertFalse(any(page.get_links() for page in report))

    def test_internal_link_page_change(self):
        def linked(target):
            with simple(pages=3) as doc:
                doc[0].insert_link({"kind":pdf.LINK_GOTO,"from":pdf.Rect(55,70,155,95),
                                    "page":target,"to":pdf.Point(0,20)})
                return pdf.open("pdf",doc.tobytes())
        with linked(1) as old, linked(2) as new:
            result = compare.compare(old,new)
            self.assertEqual(result["changed"],[(0,0)])
            box, left, right = result["links"][0,0][0]
            self.assertIn("Page 2",left)
            self.assertIn("Page 3",right)

    def test_overlapping_links_preserve_multiplicity(self):
        def linked(labels):
            with simple() as doc:
                page = doc[0]
                for value in labels:
                    page.insert_link({"kind": pdf.LINK_URI, "from": pdf.Rect(55,70,155,95),
                                      "uri": "https://example.org/" + value})
                return pdf.open("pdf", doc.tobytes())

        with linked("aab") as old, linked("baa") as reordered, linked("ba") as reduced:
            self.assertEqual(len(old[0].get_links()), 3)
            self.assertEqual(compare.compare(old, reordered)["changed"], [])
            result = compare.compare(old, reduced)
            self.assertEqual(result["changed"], [(0,0)])
            change, = result["links"][0,0]
            self.assertEqual(change[1:], ("https://example.org/a", None))
            with pdf.open("pdf", compare.report(old, reduced, "a", "b", result)) as report:
                self.assertIn("Removed", report[-1].get_text())
                self.assertFalse(any(p.get_links() for p in report))

    def test_repeated_header_with_different_graphics(self):
        def forms(positions):
            doc = pdf.open()
            for x in positions:
                page = doc.new_page(width=240, height=140)
                page.insert_text((20,20), "Inspection sheet")
                page.draw_rect((x,40,x+15,80), fill=(.2,.4,.6))
            return doc
        with forms([10,50,80]) as old, forms([10,120,50,80]) as new:
            self.assertEqual(compare.compare(old,new)["changed"], [(None,1)])
            self.assertEqual(compare.compare(new,old)["changed"], [(1,None)])
        with forms([10,50,80]) as old, forms([10,120,80]) as new:
            self.assertEqual(compare.compare(old,new)["changed"], [(1,1)])

    def test_sticky_note_text_only_and_mixed_report(self):
        def noted(text, uri=None):
            with simple() as doc:
                page = doc[0]
                page.set_rotation(90)
                if text is not None:
                    page.add_text_annot((120,120), text)
                if uri:
                    page.insert_link({"kind": pdf.LINK_URI, "from": pdf.Rect(50,60,180,85), "uri": uri})
                return pdf.open("pdf", doc.tobytes())

        with noted("Draft") as old, noted("Approved") as new, noted(None) as bare:
            self.assertEqual(compare.compare(old,new)["changed"], [(0,0)])
            self.assertEqual(compare.compare(old,old)["changed"], [])
            for a,b,pair in ((old,bare,("Draft",None)), (bare,new,(None,"Approved"))):
                self.assertEqual(compare.compare(a,b)["notes"][0,0][0][1:],pair)
        with noted("Draft", "https://example.org/a") as old, noted("Approved\n" + "x"*2200 + "ENDNOTE", "https://example.org/b") as new:
            result = compare.compare(old,new)
            with pdf.open("pdf",compare.report(old,new,"a","b",result)) as report:
                text = " ".join(p.get_text() for p in report).replace("\xa0"," ")
                for phrase in ("1 sticky note change","Draft","Approved","ENDNOTE","https://example.org/b"):
                    self.assertIn(phrase,text)
                self.assertTrue({"Link changes 1","Sticky note changes 1","Sticky note changes 2"} <= {row[1] for row in report.get_toc()})
                self.assertFalse(any(p.get_links() for p in report))

    def test_sticky_note_markup_stays_literal(self):
        markup = '<a href="https://example.org/">Review & sign</a>'
        with simple() as old, simple() as new:
            old[0].add_text_annot((100,140), "Pending")
            new[0].add_text_annot((100,140), markup)
            result = compare.compare(old,new)
            self.assertEqual(result["links"], {})
            with pdf.open("pdf",compare.report(old,new,"a","b",result)) as report:
                details = report[-1].get_text().replace("\xa0"," ")
                self.assertIn(markup, details)
                self.assertFalse(any(p.get_links() or list(p.annots()) for p in report))
            page = new[0]
            self.assertEqual(next(page.annots()).info["content"], markup)

    def test_report_releases_both_copies_when_second_bake_fails(self):
        copies = []
        bake = pdf.Document.bake

        def fail_second(doc):
            copies.append(doc)
            if len(copies) == 2:
                raise RuntimeError("synthetic flatten failure")
            return bake(doc)

        with simple("Before") as old, simple("After") as new:
            result = compare.compare(old, new)
            with patch.object(pdf.Document, "bake", fail_second):
                with self.assertRaisesRegex(RuntimeError, "synthetic flatten failure"):
                    compare.report(old, new, "before", "after", result)
            self.assertEqual([doc.is_closed for doc in copies], [True, True])
            with pdf.open("pdf", compare.report(old, new, "before", "after", result)) as retry:
                self.assertIn("Before", retry[1].get_text())
                self.assertIn("After", retry[1].get_text())

    def test_blank_and_turned_pages(self):
        old, new = pdf.open(), pdf.open()
        old.new_page()
        new.new_page().set_rotation(90)
        result = compare.compare(old, new)
        self.assertEqual(result["changed"], [(0, 0)])
        sources = [doc.tobytes(no_new_id=True) for doc in (old, new)]
        compare.report(old, new, "a", "b", result)
        for doc, before in zip((old, new), sources):
            with self.subTest(rotation=doc[0].rotation):
                self.assertTrue(doc.tobytes(no_new_id=True) == before, "Report changed input")


class WindowTests(EasyTests):
    def test_sign_from_the_window(self):
        path = self.open(pages=2)
        folder = self.w.data.root/"Certificates"
        folder.mkdir(exist_ok=True)
        for old in folder.glob("Test Person*.pfx"):
            old.unlink()
        maker = trust.CreateDialog(self.w, folder)
        for field, text in ((maker.name, "Test Person"), (maker.password, "secret12"), (maker.again, "secret1")):
            field.setText(text)
        maker.accept()
        self.assertIn("match", maker.note.text())
        maker.again.setText("secret12")
        maker.accept()
        self.assertTrue(maker.path.exists())

        def run(dialog):
            dialog.source.setCurrentIndex(dialog.source.findText("Test Person"))
            dialog.password.setText("wrong")
            dialog.accept()
            self.assertIn("password is wrong", dialog.note.text())
            dialog.password.setText("secret12")
            dialog.accept()
            return dialog.result()
        target = path.with_name("bill - signed.pdf")
        with patch.object(trust.CertificateDialog, "exec", run), patch.object(self.w, "destination", return_value=str(target)):
            self.assertTrue(self.w.sign_certificate())
        self.assertEqual(self.w.path, target.resolve())
        self.assertFalse(self.w.doc.dirty)
        self.assertEqual(certificates.final_status(certificates.check(target.read_bytes())[0]), "good")
        shown = []
        with patch.object(trust.SignaturesDialog, "exec", lambda dialog: shown.extend(dialog.titles)):
            self.w.check_signatures()
        self.assertEqual(shown, ["Signature valid"], "the own certificate is known")
        self.assertEqual(len(certificates.check(path.read_bytes())), 0)

    def test_protected_note_compare_cancel_and_warning(self):
        current = self.open("current.pdf", pages=1)
        previous = self.root/"protected.pdf"
        with pdf.open(current) as doc:
            doc[0].add_text_annot((140,180), "Private draft")
            doc.save(previous, encryption=pdf.PDF_ENCRYPT_AES_256,
                     owner_pw="fixture-owner", user_pw="fixture-reader")
        originals = [p.read_bytes() for p in (current, previous)]
        tabs = len(self.w.sessions)
        with patch("main.QInputDialog.getText", return_value=("", False)):
            self.assertFalse(self.w.run_compare(previous))
        self.assertEqual(self.w.path, current.resolve())
        self.assertEqual(len(self.w.sessions), tabs)
        with patch("main.QInputDialog.getText", return_value=("fixture-reader", True)), \
                patch.object(self.w, "notice") as notice:
            self.assertTrue(self.w.run_compare(previous))
        self.assertIn("report has no password", notice.call_args.args[0])
        self.assertFalse(self.w.doc.pdf.needs_pass)
        details = self.w.doc.pdf[-1].get_text().replace("\xa0", " ")
        self.assertIn("Private draft", details)
        self.assertIn("Removed", details)
        self.assertEqual([p.read_bytes() for p in (current, previous)], originals)

    def test_compare_unsaved_note_preserves_undo_and_report(self):
        source = self.open("working.pdf", pages=1)
        original = source.read_bytes()
        baseline = self.root/"baseline.pdf"
        baseline.write_bytes(original)
        index = self.w.files.currentIndex()
        self.assertTrue(self.w.change(lambda: self.w.doc.page.add_text_annot((140,180), "Unsaved draft")))
        self.assertTrue(self.w.run_compare(baseline))
        report = self.w.files.currentIndex()
        self.assertNotEqual(index, report)
        self.assertIn("Unsaved draft", self.w.doc.pdf[-1].get_text().replace("\xa0", " "))
        self.w.files.setCurrentIndex(index)
        self.assertTrue(self.w.doc.dirty)
        self.w.undo.click()
        self.assertFalse(self.w.doc.dirty)
        self.assertFalse(list(self.w.doc.page.annots()))
        self.w.files.setCurrentIndex(report)
        self.assertIn("Unsaved draft", self.w.doc.pdf[-1].get_text().replace("\xa0", " "))
        self.w.files.setCurrentIndex(index)
        self.w.redo.click()
        page = self.w.doc.page
        self.assertEqual([a.info["content"] for a in page.annots()], ["Unsaved draft"])
        self.assertTrue(self.w.doc.dirty)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(baseline.read_bytes(), original)

    def test_save_as_current_signed_path_warns(self):
        with simple() as doc:
            signer = certificates.from_file(certificates.create(self.root/"qa.pfx", "Sample QA", "sample12"), "sample12")
            signed = certificates.sign(doc.tobytes(), signer, 0, certificates.place(doc[0], "Bottom right"))
        path = self.root/"signed.pdf"
        path.write_bytes(signed)
        self.assertTrue(self.w.open_path(path))
        self.w.rotate()
        with patch.object(self.w, "destination", return_value=str(path)), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as prompt:
            self.assertFalse(self.w.save_as())
            self.assertIn("signature", prompt.call_args.args[2])
        self.assertEqual(path.read_bytes(), signed)
        self.assertTrue(self.w.doc.dirty)

    def test_compare_opens_a_report(self):
        first = self.open("first.pdf", pages=2)
        second = self.make("second.pdf", pages=2, text="Receipt total amount")
        self.assertTrue(self.w.run_compare(second))
        self.assertEqual(self.w.path.name, "Comparison.pdf")
        self.assertEqual(len(self.w.doc.pdf), 3)
        self.w.open_path(first)
        with patch.object(QMessageBox, "information") as told:
            self.assertTrue(self.w.run_compare(self.make("third.pdf", pages=2)))
        self.assertIn("No differences", told.call_args[0][2])


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_"):
        setattr(WindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
