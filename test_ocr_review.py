"""Two-pass review using generated scans and controlled word differences."""
import unittest
from unittest.mock import patch

import pymupdf as pdf
from PySide6.QtWidgets import QCheckBox

import ocr_review
import studio
import reading
from test_easy import EasyTests
from test_reading import notice, scanned, HINDI, found


def layer(values, turn=0):
    with pdf.open() as doc:
        page = doc.new_page(width=420, height=300)
        for n, word in enumerate(values):
            if word:
                page.insert_text((30+100*n, 70), word, fontsize=15, render_mode=3)
        if turn:
            doc.set_metadata({"keywords": f"turn={turn}"})
        return doc.tobytes()


class ReviewTests(EasyTests):
    def open_scan(self, turn=0):
        with scanned(notice((.05, .1, .35), 0xffffff)) as doc:
            doc[0].set_rotation(turn)
            doc.new_page().insert_text((20, 70), "Keep this page")
            doc.save(self.root/"scan.pdf")
        self.assertTrue(self.w.open_path(self.root/"scan.pdf"))

    def run_dialog(self, review=True):
        def choose(dialog):
            control = dialog.findChild(QCheckBox)
            self.assertFalse(control.isChecked())
            control.setChecked(review)
            dialog.accept()
            return dialog.result()
        with patch.object(studio.Sheet, "exec", choose):
            self.w.recognize_text()

    def test_missing_word_does_not_shift_repeated_words(self):
        a = layer(["same", "lost", "same", "five"])
        b = layer(["same", "", "same", "fire"])
        flags = list(ocr_review.differences(a, b, pdf.Rect(0, 0, 840, 600)))
        self.assertEqual([f[1:] for f in flags], [("lost", ""), ("five", "fire")])
        self.assertAlmostEqual(flags[0][0].x0, 260, delta=1)
        self.assertFalse(list(ocr_review.differences(a, a, pdf.Rect(0, 0, 420, 300))))

    def test_cancel_second_pass_is_atomic(self):
        self.open_scan()
        with patch.object(self.w, "read_words", side_effect=[{0:layer(["hello"])}, None]):
            self.run_dialog()
        self.assertFalse(self.w.doc.dirty)
        self.assertFalse(self.w.doc.pdf[0].get_text())
        self.assertIn("cancelled", self.w.status.text())

    def test_default_uses_only_one_pass(self):
        self.open_scan()
        with patch.object(self.w, "read_words", return_value={0:layer(["hello"])}) as read:
            self.run_dialog(False)
        self.assertEqual(read.call_count, 1)
        self.assertIn("hello", self.w.doc.pdf[0].get_text())

    def test_turned_preview_navigation_and_undo(self):
        self.open_scan(270)
        first = layer(["total", "same", "bill"], 90)
        second = layer(["t0tal", "same", "ball"])
        def check(dialog):
            self.assertEqual(dialog.listing.topLevelItemCount(), 2)
            dialog.listing.setCurrentItem(dialog.listing.topLevelItem(1))
            self.assertFalse(dialog.preview.pixmap().isNull())
            number, box = self.w.canvas.review_word
            self.assertEqual(number, 0)
            self.assertAlmostEqual(box.x0, 230, delta=1)
            self.assertEqual(self.w.doc.pdf[0].rotation, 0)
            return 1
        with patch.object(self.w, "read_words", side_effect=[{0:first}, {0:second}]) as read, patch.object(ocr_review.Review, "exec", check):
            self.run_dialog()
        data = read.call_args.args[0][0][1]
        self.assertGreater(pdf.Pixmap(data).width, pdf.Pixmap(data).height)
        self.assertIsNone(self.w.canvas.review_word)
        self.assertIn("bill", self.w.doc.pdf[0].get_text())
        self.assertNotIn("ball", self.w.doc.pdf[0].get_text())
        self.w.undo.click()
        self.assertEqual(self.w.doc.pdf[0].rotation, 270)
        self.assertFalse(self.w.doc.pdf[0].get_text())

    def test_close_returns_to_first_scan_and_go_stays_on_choice(self):
        with scanned(notice((.05, .1, .35), 0xffffff)) as doc:
            doc.fullcopy_page(0)
            doc.save(self.root/"pair.pdf")
        self.assertTrue(self.w.open_path(self.root/"pair.pdf"))
        first = {0:layer(["one"]), 1:layer(["two"])}
        second = {0:layer(["one"]), 1:layer(["too"])}
        for result in (0, 1):
            def select(dialog):
                self.assertEqual(self.w.doc.index, 1)
                return result
            with patch.object(self.w, "read_words", side_effect=[first, second]), patch.object(ocr_review.Review, "exec", select):
                self.run_dialog()
            self.assertEqual(self.w.doc.index, result)
            self.w.undo.click()

    def test_real_english_hindi_scan_keeps_artwork(self):
        self.open_scan()
        before = self.w.doc.pdf[0].get_pixmap().digest
        with patch.object(self.w, "read_words", wraps=self.w.read_words) as read, patch.object(ocr_review.Review, "exec", return_value=0):
            self.run_dialog()
        self.assertEqual(read.call_count, 2)
        for call in read.call_args_list:
            self.assertEqual([job[0] for job in call.args[0]], [0])
        page = self.w.doc.pdf[0]
        self.assertEqual(page.get_pixmap().digest, before)
        self.assertIn("Reading", page.get_text())
        self.assertEqual(found(page.get_text(), HINDI), 3)
        self.assertEqual(self.w.doc.pdf[1].get_text().strip(), "Keep this page")


for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(ReviewTests):
        setattr(ReviewTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()

