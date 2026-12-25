"""Multi-frame image import and partial-failure regression tests."""
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import unittest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from main import application,Window
from image_import import image_pages


def tiff_fixture():
    data=bytearray(b"II"+struct.pack("<HI",42,8))
    previous=None
    for width,height,color in [(16,12,(255,0,0)),(12,16,(0,0,255))]:
        if len(data)%2:
            data.append(0)
        start=len(data)
        if previous is not None:
            struct.pack_into("<I",data,previous,start)
        bits=start+126
        pixels=bits+6
        entries=[
            (256,4,1,width),(257,4,1,height),(258,3,3,bits),
            (259,3,1,1),(262,3,1,2),(273,4,1,pixels),
            (277,3,1,3),(278,4,1,height),(279,4,1,width*height*3),
            (284,3,1,1),
        ]
        data.extend(struct.pack("<H",len(entries)))
        for entry in entries:
            data.extend(struct.pack("<HHII",*entry))
        previous=len(data)
        data.extend(struct.pack("<I",0))
        data.extend(struct.pack("<HHH",8,8,8))
        data.extend(bytes(color)*(width*height))
    return bytes(data)


class ImageImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=application()
        cls.app.setProperty("testMode",True)

    def test_every_tiff_page_is_imported_in_order_and_orientation(self):
        window=Window()
        with TemporaryDirectory() as folder:
            source=Path(folder)/"scan.tiff"
            source.write_bytes(tiff_fixture())
            window.combine([source],images=True)
            self.assertEqual(len(window.doc.pdf),2)
            first,second=window.doc.pdf[0],window.doc.pdf[1]
            self.assertGreater(first.rect.width,first.rect.height)
            self.assertLess(second.rect.width,second.rect.height)
            self.assertEqual(first.get_pixmap().pixel(421,297),(255,0,0))
            self.assertEqual(second.get_pixmap().pixel(297,421),(0,0,255))
            window.doc.saved=window.doc.rev
        window.close()

    def test_single_image_keeps_single_page_behavior(self):
        with TemporaryDirectory() as folder:
            source=Path(folder)/"single.png"
            image=QImage(12,8,QImage.Format.Format_RGB888)
            image.fill(Qt.GlobalColor.green)
            self.assertTrue(image.save(str(source)))
            self.assertEqual(len(list(image_pages(source))),1)

    def test_bad_later_frame_does_not_modify_open_document(self):
        window=Window()
        window.blank()
        original=window.doc
        failures=[]
        window.error=lambda error:failures.append(str(error))
        with TemporaryDirectory() as folder:
            source=Path(folder)/"damaged.tiff"
            source.write_bytes(tiff_fixture()[:-100])
            window.combine([source],images=True)
        self.assertTrue(failures)
        self.assertIn("page 2",failures[0])
        self.assertIs(window.doc,original)
        self.assertEqual(len(window.doc.pdf),1)
        self.assertFalse(window.doc.past)
        window.doc.saved=window.doc.rev
        window.close()


if __name__=="__main__":
    unittest.main(verbosity=2)

