"""Passwords, reader limits, stamps on many pages, initials and batch jobs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest

import pymupdf as pdf
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QInputDialog

import batch
import objects
import protection
from document import PasswordRequired, open_pdf, write_copy
from main import Window, application
from stamps import StampDialog, draw_stamp, from_recipe
from widgets import ProtectDialog, SignatureDialog, typed_signature

ONLY_PRINT = protection.PRINT


class ProtectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        self.folder = TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.folder.name)
        self.w = Window()
        self.w.error = lambda e: self.fail(str(e))

    def tearDown(self):
        for session in self.w.sessions:
            session.doc.saved = session.doc.rev
        self.w.close()
        self.folder.cleanup()

    def make(self, name="a.pdf", pages=3, password=None, rotations=()):
        path = self.root/name
        with pdf.open() as doc:
            for n in range(pages):
                doc.new_page().insert_text((60, 90), f"Page {n+1} code 00123")
            for n, turn in enumerate(rotations):
                doc[n].set_rotation(turn)
            write_copy(doc, path, password)
        return path

    def reader(self, path, password):
        with pdf.open(path) as doc:
            access = doc.authenticate(password)
            return access, bool(doc.permissions & protection.PRINT), bool(doc.permissions & protection.COPY), bool(doc.permissions & protection.EDIT)

    def test_limits_with_and_without_opening_password(self):
        for opening in ("open-me", ""):
            path = self.make("l.pdf", password=protection.Password("full-pass", opening, ONLY_PRINT))
            access, printing, copying, editing = self.reader(path, opening)
            self.assertTrue(access & 2)
            self.assertEqual((printing, copying, editing), (True, False, False))
            self.assertTrue(self.reader(path, "full-pass")[0] & 4)
            with self.assertRaises(PasswordRequired):
                open_pdf(path, opening or None)
            known = protection.describe(open_pdf(path, "full-pass"), "full-pass")
            self.assertEqual((known.opening, known.allowed & protection.FULL & ~pdf.PDF_PERM_ACCESSIBILITY), ("" if not opening else None, ONLY_PRINT))
        with self.assertRaises(ValueError):
            write_copy(pdf.open(path), self.root/"x.pdf", protection.Password("full-pass", ""))

    def test_plain_password_still_gives_full_access(self):
        path = self.make(password="one-pass")
        self.assertEqual(self.reader(path, "one-pass")[1:], (True, True, True))
        self.assertNotIsInstance(protection.describe(open_pdf(path, "one-pass"), "one-pass"), protection.Password)

    def edit_and_save(self, path, answers):
        replies = iter(answers)
        with patch.object(QInputDialog, "getText", side_effect=lambda *a, **k: next(replies)):
            self.assertTrue(self.w.open_path(path))
            self.w.rotate()
            self.w.travel()
            self.w.rotate()
            return self.w.save()

    def test_editing_a_limited_file_keeps_both_passwords_and_limits(self):
        path = self.make(password=protection.Password("full-pass", "open-me", ONLY_PRINT))
        self.assertTrue(self.edit_and_save(path, [("full-pass", True), ("wrong", True), ("open-me", True)]))
        self.assertEqual(self.reader(path, "open-me")[1:], (True, False, False))
        self.assertTrue(self.reader(path, "full-pass")[0] & 4)
        self.assertEqual(self.reader(path, "wrong")[0], 0)
        self.w.rotate()
        self.assertTrue(self.w.save(), "The opening password is asked for only once")

    def test_cancelling_the_opening_password_leaves_the_file_alone(self):
        path = self.make(password=protection.Password("full-pass", "open-me", ONLY_PRINT))
        before = path.read_bytes()
        self.assertFalse(self.edit_and_save(path, [("full-pass", True), ("", False)]))
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(self.w.doc.dirty)

    def test_blank_opening_password_is_kept_without_asking(self):
        path = self.make(password=protection.Password("full-pass", "", ONLY_PRINT))
        self.assertTrue(self.edit_and_save(path, [("full-pass", True)]))
        self.assertEqual(self.reader(path, "")[1:], (True, False, False))

    def test_protect_dialog_rules(self):
        d = ProtectDialog(self.w)
        d.limit.setChecked(True)
        self.assertFalse(d.ok.isEnabled())
        d.full.setText("full-pass")
        d.full_confirm.setText("full-pass")
        self.assertTrue(d.ok.isEnabled())
        value = d.value()
        self.assertEqual((str(value), value.opening, bool(value.allowed & protection.COPY)), ("full-pass", "", False))
        d.password.setText("full-pass")
        d.confirm.setText("full-pass")
        self.assertFalse(d.ok.isEnabled(), "The same password twice would cancel the limits")
        d.password.setText("open-me")
        d.confirm.setText("open-me")
        self.assertTrue(d.ok.isEnabled())
        d.copying.setChecked(True)
        d.editing.setChecked(True)
        self.assertFalse(d.ok.isEnabled())

    def test_stamp_on_many_pages_with_rotation(self):
        path = self.make(pages=4, rotations=(0, 90, 180, 270))
        self.w.open_path(path)
        data = draw_stamp("Round", "MH Logistics", "", "Pune", color="#c4202b", ink=False)
        doc = self.w.doc
        self.w.add_item(0, {"kind": "Stamp"}, (430, 640, 535, 745), data)
        size = len(doc.pdf.tobytes(garbage=3, deflate=True))
        self.w.spread_to(0, self.w.canvas.selected[1], [0, 1, 2, 3])
        upright = doc.pdf[0].get_pixmap(clip=(430, 640, 535, 745), alpha=False)
        for n in range(4):
            page = doc.pdf[n]
            (_, box, meta, _), = objects.listing(doc.pdf, page)
            self.assertAlmostEqual(page.rect.width-box.x1, 595-535, delta=1)
            self.assertAlmostEqual(page.rect.height-box.y1, 842-745, delta=1)
            shown = page.get_pixmap(clip=box, alpha=False)
            self.assertEqual((shown.width, shown.height), (upright.width, upright.height))
            # The company name is at the top on every page, whichever way the page is turned.
            different = sum(abs(a-b) > 90 for a, b in zip(shown.samples[::7], upright.samples[::7]))/len(upright.samples[::7])
            self.assertLess(different, .06, f"page {n+1}")
        self.assertLess(len(doc.pdf.tobytes(garbage=3, deflate=True)), size*1.5, "The picture must be stored once")
        self.w.canvas.choose(2, objects.listing(doc.pdf, doc.pdf[2])[0][0])
        self.w.delete_set()
        self.assertFalse(any(objects.listing(doc.pdf, p) for p in doc.pdf))
        self.w.travel()
        self.assertEqual(sum(len(objects.listing(self.w.doc.pdf, p)) for p in self.w.doc.pdf), 4)

    def test_stamp_shapes_logo_and_library(self):
        logo = typed_signature("M")
        for shape in ("Round", "Oval", "Rectangle", "Signatory"):
            image = QImage.fromData(draw_stamp(shape, "MH Logistics", "PAID", "Pune", logo=logo))
            self.assertFalse(image.isNull())
            self.assertEqual(image.pixelColor(1, 1).alpha(), 0)
        d = StampDialog(self.w, self.w.settings)
        d.top.setText("MH Logistics")
        d.logo = logo
        d.date.setChecked(True)
        d.keep.setChecked(True)
        d.apply()
        again = StampDialog(self.w, self.w.settings)
        self.assertEqual(again.logo, logo)
        saved, = again.folder.glob("stamp-*.json")
        recipe = json.loads(saved.read_text(encoding="utf-8"))
        with patch("stamps.today", return_value="01 JAN 2031"):
            later = from_recipe(recipe)
        self.assertNotEqual(later, d.result_data, "A saved stamp uses the current date")
        saved.write_text("broken")
        StampDialog(self.w, self.w.settings)

    def test_initials_and_signature_details(self):
        folder = self.w.data.root/"Signatures"
        d = SignatureDialog(self.w, folder)
        d.tabs.setCurrentIndex(1)
        d.set_initials(True)
        d.name.setText("AR")
        d.keep.setChecked(True)
        d.apply()
        self.assertEqual(d.result_data, typed_signature("AR"))
        d = SignatureDialog(self.w, folder)
        self.assertEqual(d.saved.count(), 0)
        d.set_initials(True)
        self.assertEqual(d.saved.count(), 2)
        d.set_initials(False)
        d.tabs.setCurrentIndex(1)
        d.name.setText("Asha Rao")
        plain = QImage.fromData(typed_signature("Asha Rao")).height()
        d.dated.setChecked(True)
        d.named.setChecked(True)
        d.printed.setText("Director")
        d.apply()
        self.assertGreater(QImage.fromData(d.result_data).height(), plain+40)

    def test_batch_lock_unlock_and_failures(self):
        out = self.root/"out"
        out.mkdir()
        notes = self.root/"notes.txt"
        notes.write_text("Plain notes 00123")
        other = self.make("other.pdf", password="different")
        files = [self.make("a.pdf"), notes, other, self.root/"missing.pdf"]
        before = files[0].read_bytes()
        results = batch.run(files, out, "lock", "shared-pass", self.root)
        self.assertEqual([bool(r[1]) for r in results], [True, True, False, False])
        self.assertIn("Already has a password", results[2][2])
        self.assertEqual(files[0].read_bytes(), before)
        self.assertTrue(self.reader(results[0][1], "shared-pass")[0])
        again = batch.run([files[0]], out, "lock", "shared-pass", self.root)
        self.assertNotEqual(again[0][1], results[0][1], "Results never replace earlier files")
        locked = [results[0][1], results[1][1], other, files[0]]
        opened = batch.run(locked, out, "unlock", "shared-pass", self.root)
        self.assertEqual([bool(r[1]) for r in opened], [True, True, False, False])
        self.assertIn("doesn’t match", opened[2][2])
        self.assertIn("Has no password", opened[3][2])
        with pdf.open(opened[1][1]) as doc:
            self.assertFalse(doc.needs_pass)
            self.assertIn("00123", doc[0].get_text())

    def test_batch_convert_and_cancel(self):
        out = self.root/"out"
        out.mkdir()
        files = [self.make("a.pdf", pages=2), self.make("b.pdf", pages=1)]
        self.assertTrue(all(r[1] for r in batch.run(files, out, "docx", "", self.root)))
        self.assertEqual({p.name for p in out.iterdir()}, {"a.docx", "b.docx"})
        pictures = batch.run(files, out, "jpg", "", self.root)
        self.assertEqual(len(list(Path(pictures[0][1]).glob("*.jpg"))), 2)
        calls = iter([True]+[False]*50)
        stopped = batch.run(files, out, "docx", "", self.root, tick=lambda: next(calls))
        self.assertEqual([r[2] for r in stopped], ["Cancelled", "Cancelled"])
        self.assertFalse([p for p in out.iterdir() if p.name.startswith(".")])

    def test_batch_window(self):
        from batch_dialog import BatchDialog
        d = BatchDialog(self.w)
        d.add([self.make("a.pdf"), self.root/"a.pdf", self.root/"song.mp3"])
        self.assertEqual(d.files.count(), 1)
        d.action.setCurrentIndex(d.action.findData("lock"))
        self.assertFalse(d.start_button.isEnabled())
        d.password.setText("shared-pass")
        d.confirm.setText("shared-pass")
        self.assertTrue(d.start_button.isEnabled())
        out = self.root/"out"
        out.mkdir()
        d.work(str(out))
        self.assertIn("a - locked.pdf", d.files.item(0).text())
        self.assertFalse(d.running)


if __name__ == "__main__":
    unittest.main(verbosity=2)
