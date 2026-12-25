"""Files attached to a PDF, and copying part of a page as a picture."""
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import pymupdf as pdf

import attachments
from test_easy import EasyTests


class AttachmentTests(unittest.TestCase):
    def test_list_add_read_remove(self):
        with pdf.open() as doc:
            page = doc.new_page()
            self.assertEqual(attachments.listed(doc), [])
            first = attachments.add(doc, "bill.csv", b"a,b\n1,2\n", "Rows")
            second = attachments.add(doc, "bill.csv", b"other")
            self.assertEqual((first, second), ("bill.csv", "bill (2).csv"))
            page.add_file_annot((40, 40), b"clip", "photo.jpg")
            files = attachments.listed(doc)
            self.assertEqual([f.name for f in files], ["bill.csv", "bill (2).csv", "photo.jpg"])
            self.assertEqual([f.page for f in files], [None, None, 0])
            self.assertEqual(files[0].description, "Rows")
            self.assertEqual(attachments.content(doc, files[0]), b"a,b\n1,2\n")
            self.assertEqual(attachments.content(doc, files[2]), b"clip")
            saved = pdf.open(stream=doc.tobytes())
        with saved:
            files = attachments.listed(saved)
            self.assertEqual(len(files), 3)
            attachments.remove(saved, files[2])
            attachments.remove(saved, files[0])
            self.assertEqual([f.name for f in attachments.listed(saved)], ["bill (2).csv"])

    def test_names_from_a_pdf_are_made_safe(self):
        self.assertEqual(attachments.clean("..\\..\\Windows\\evil.txt"), "evil.txt")
        self.assertEqual(attachments.clean("a/b/c:d?.txt"), "c_d_.txt")
        self.assertEqual(attachments.clean("  . "), "attached file")
        self.assertTrue(attachments.risky("setup.EXE"))
        self.assertTrue(attachments.risky("run.ps1"))
        self.assertTrue(attachments.risky("no suffix"))
        self.assertFalse(attachments.risky("photo.jpg"))

    def test_sizes(self):
        self.assertEqual(attachments.size_text(1), "1 byte")
        self.assertEqual(attachments.size_text(900), "900 bytes")
        self.assertEqual(attachments.size_text(1536), "1.5 KB")
        self.assertEqual(attachments.size_text(25 * 1024**2), "25 MB")

    def test_too_large(self):
        with pdf.open() as doc, patch.object(attachments, "LIMIT", 10):
            doc.new_page()
            with self.assertRaises(ValueError):
                attachments.add(doc, "big.bin", b"x" * 11)


class AttachedWindowTests(EasyTests):
    def open_with_files(self):
        path = self.make(pages=2)
        with pdf.open(path) as doc:
            doc.embfile_add("report.pdf", self.small_pdf(), filename="report.pdf", ufilename="report.pdf")
            doc.embfile_add("setup.exe", b"MZ", filename="setup.exe", ufilename="setup.exe")
            doc[1].add_file_annot((50, 50), b"name,amount\nA,5\n", "list.csv")
            doc.saveIncr()
        self.assertTrue(self.w.open_path(path))
        QTest.qWait(100)
        return path

    def small_pdf(self):
        with pdf.open() as doc:
            doc.new_page().insert_text((60, 100), "Inside the attachment", fontsize=14)
            return doc.tobytes()

    def test_files_tab_lists_and_counts(self):
        self.open_with_files()
        self.assertEqual(self.w.side_tabs["Files"].text(), "Files (3)")
        self.assertIn("3 attached files", self.w.status.text())
        self.w.side_tabs["Files"].click()
        listing = self.w.file_list
        self.assertTrue(listing.isVisible())
        self.assertEqual(listing.count(), 3)
        self.assertIn("report.pdf", listing.item(0).text())
        self.assertIn("page 2", listing.item(2).text())
        self.assertFalse(self.w.no_files.isVisible())

    def test_no_files(self):
        self.open()
        self.assertEqual(self.w.side_tabs["Files"].text(), "Files")
        self.w.side_tabs["Files"].click()
        self.assertFalse(self.w.file_list.isVisible())
        self.assertTrue(self.w.no_files.isVisible())
        self.assertFalse(self.w.file_buttons["Open"].isEnabled())

    def test_open_attached_pdf_in_a_tab(self):
        self.open_with_files()
        self.w.side_tabs["Files"].click()
        self.w.file_list.setCurrentRow(0)
        self.w.open_attached()
        self.assertEqual(len(self.w.sessions), 2)
        self.assertEqual(self.w.current.path.name, "report.pdf")
        self.assertIn("Inside the attachment", self.w.doc.pdf[0].get_text())

    def test_programs_are_not_opened(self):
        self.open_with_files()
        self.w.side_tabs["Files"].click()
        self.w.file_list.setCurrentRow(1)
        with patch.object(self.w, "launch") as launch:
            self.w.open_attached()
        launch.assert_not_called()
        self.assertIn("Save a copy", self.w.status.text())

    def test_other_files_open_from_the_data_folder(self):
        self.open_with_files()
        self.w.side_tabs["Files"].click()
        self.w.file_list.setCurrentRow(2)
        with patch.object(self.w, "launch") as launch:
            self.w.open_attached()
        opened = launch.call_args[0][0]
        self.assertEqual(opened.name, "list.csv")
        self.assertTrue(opened.is_relative_to(self.w.data.root / "Temp"))
        self.assertEqual(opened.read_bytes(), b"name,amount\nA,5\n")

    def test_save_a_copy(self):
        self.open_with_files()
        self.w.side_tabs["Files"].click()
        self.w.file_list.setCurrentRow(2)
        target = self.root / "saved list.csv"
        with patch("main.QFileDialog.getSaveFileName", return_value=(str(target), "")):
            self.w.save_attached()
        self.assertEqual(target.read_bytes(), b"name,amount\nA,5\n")

    def test_add_and_remove_with_undo(self):
        self.open()
        extra = self.root / "photo.jpg"
        extra.write_bytes(b"\xff\xd8 picture")
        self.w.side_tabs["Files"].click()
        self.w.attach_paths([str(extra)])
        self.assertEqual(self.w.file_list.count(), 1)
        self.assertEqual(self.w.side_tabs["Files"].text(), "Files (1)")
        self.assertTrue(self.w.doc.dirty)
        self.w.file_list.setCurrentRow(0)
        with patch("main.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.w.remove_attached()
        self.assertEqual(self.w.file_list.count(), 0)
        self.w.travel()
        self.assertEqual(self.w.file_list.count(), 1)
        self.assertEqual(attachments.content(self.w.doc.pdf, attachments.listed(self.w.doc.pdf)[0]), b"\xff\xd8 picture")

    def test_attached_files_survive_saving(self):
        path = self.open()
        extra = self.root / "notes.txt"
        extra.write_text("keep me")
        self.w.attach_paths([str(extra)])
        self.assertTrue(self.w.save())
        with pdf.open(path) as doc:
            self.assertEqual(doc.embfile_get("notes.txt"), b"keep me")

    def test_snapshot_copies_a_sharp_picture(self):
        self.open()
        self.w.select("Snapshot")
        with Clipboard() as board:
            self.w.extra_area("Snapshot", pdf.Rect(50, 80, 250, 140), (0, 0, 0), 1)
        image = board.image()
        self.assertTrue(QImage.fromData(board.png()).size() == image.size())
        self.assertFalse(image.isNull())
        # 200 by 60 points at 200 dpi
        self.assertAlmostEqual(image.width(), 556, delta=3)
        self.assertAlmostEqual(image.height(), 167, delta=3)
        self.assertIn("Copied", self.w.status.text())
        self.assertTrue(dark_pixels(image) > 200)
        self.assertFalse(self.w.doc.dirty)

    def test_snapshot_on_a_turned_page(self):
        path = self.make(pages=1)
        with pdf.open(path) as doc:
            doc[0].draw_rect(pdf.Rect(400, 700, 500, 800), color=None, fill=(0, 0, 0))
            doc[0].set_rotation(90)
            shown = pdf.Rect(400, 700, 500, 800) * doc[0].rotation_matrix
            doc.saveIncr()
        self.assertTrue(self.w.open_path(path))
        with Clipboard() as board:
            self.w.extra_area("Snapshot", shown, (0, 0, 0), 1)
        image = board.image()
        self.assertGreater(dark_pixels(image), image.width() * image.height() * .9)
        target = self.root / "turned.png"
        with patch("studio.QFileDialog.getSaveFileName", return_value=(str(target.with_suffix("")), "")):
            self.w.copy_area(shown, save=True)
        self.assertEqual(target.read_bytes(), board.png())

    def test_shift_drag_saves_same_png_as_copy(self):
        self.open()
        self.w.go(1)
        self.w.select("Snapshot")
        target = self.root / "page detail.png"
        a, b = (50, 80), (250, 140)
        with Clipboard() as board, patch("studio.QFileDialog.getSaveFileName", return_value=(str(target), "")) as dialog:
            self.drag(a, b, page=1)
            dialog.assert_not_called()
            original = board.content
            self.assertTrue(board.png())
            canvas = self.w.canvas
            QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, self.at(*b, page=1))
            QTest.mouseMove(canvas, self.at(*a, page=1))
            QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=self.at(*a, page=1))
            self.assertIs(board.content, original)
            self.assertEqual(target.read_bytes(), board.png())
            self.assertIn("page 2 snapshot.png", dialog.call_args.args[2])
            self.assertAlmostEqual(QImage(str(target)).dotsPerMeterX()*.0254, 200, delta=1)
        self.assertFalse(self.w.doc.dirty)

    def test_snapshot_cancel_and_wrong_extension(self):
        path = self.open()
        before = path.read_bytes()
        with Clipboard() as board, patch("studio.QFileDialog.getSaveFileName", side_effect=[("", ""), (str(path), "")]):
            self.w.copy_area(pdf.Rect(50, 80, 250, 140), save=True)
            self.assertIn("cancelled", self.w.status.text())
            self.w.copy_area(pdf.Rect(50, 80, 250, 140), save=True)
            self.assertIn(".png", self.w.status.text())
            self.assertIsNone(board.content)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.w.doc.dirty)

    def test_snapshot_implicit_extension_preserves_existing_file(self):
        self.open()
        target = self.root / "detail.png"
        target.write_bytes(b"original")
        with patch("studio.QFileDialog.getSaveFileName", return_value=(str(self.root/"detail"), "")), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.w.copy_area(pdf.Rect(50, 80, 250, 140), save=True)
        self.assertEqual(target.read_bytes(), b"original")

    def test_snapshot_failed_save_reports_error(self):
        self.open()
        target = self.root / "missing" / "detail.png"
        with patch("studio.QFileDialog.getSaveFileName", return_value=(str(target), "")), patch.object(self.w, "error") as error:
            self.w.copy_area(pdf.Rect(50, 80, 250, 140), save=True)
            error.assert_called_once()
        self.assertFalse(target.exists())
        self.assertFalse(self.w.doc.dirty)

    def test_snapshot_is_on_a_ribbon(self):
        self.assertTrue(self.w.ribbon_bar.buttons("Snapshot"))
        self.assertTrue(self.w.ribbon_bar.buttons("Attach file"))


class Clipboard:
    """Stands in for the Windows clipboard: other programs can take that over, and tests must not change it."""
    def __enter__(self):
        self.content = None
        self.patch = patch.object(QApplication, "clipboard", return_value=self)
        self.patch.start()
        return self

    def __exit__(self, *_):
        self.patch.stop()

    def setMimeData(self, content):
        self.content = content

    def image(self):
        return QImage(self.content.imageData()) if self.content else QImage()

    def png(self):
        return bytes(self.content.data("image/png")) if self.content else b""


def dark_pixels(image):
    image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    step = 2
    return sum(1 for y in range(0, image.height(), step) for x in range(0, image.width(), step)
               if image.pixelColor(x, y).value() < 100) * step * step


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(AttachedWindowTests):
        setattr(AttachedWindowTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
