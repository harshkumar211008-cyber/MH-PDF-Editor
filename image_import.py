"""Read every frame of a supported image document as PDF-ready PNG data."""
from pathlib import Path
from PySide6.QtGui import QImageReader
import photos
from widgets import png_bytes


def image_pages(path):
    reader=QImageReader(str(path))
    if photos.is_heic(path) or bytes(reader.format())==b"jpeg":
        yield photos.packed(path)
        return
    reader.setAutoTransform(True)
    count=max(1,reader.imageCount())
    for index in range(count):
        if index and not reader.jumpToImage(index):
            raise ValueError(f"Could not read page {index+1} of {Path(path).name}: {reader.errorString()}")
        image=reader.read()
        if image.isNull():
            raise ValueError(f"Could not read page {index+1} of {Path(path).name}: {reader.errorString()}")
        yield png_bytes(image)

