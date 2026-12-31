"""Read the words in scans and pictures.

The reading runs in separate processes, so the window keeps working, several pages are read at
once and a page can be cancelled. Colored backgrounds are evened out first, so light words on a
colored band are read as well as dark words on paper. A whole page lying sideways or upside down
is turned upright first.
"""
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from math import sqrt
from pathlib import Path

import pymupdf as pdf

ASSETS = Path(__file__).resolve().parent/"assets"
PIXELS = 11_000_000
TILE, SQUARE = 14, 23     # The background is the most common color of each square of 23 points.


def picture(page, area=None):
    """The part of the page to read, drawn as PNG: (bytes, its area on screen, dpi)."""
    area = pdf.Rect(area or page.rect) & page.rect
    if area.is_empty:
        raise ValueError("This picture is outside the page.")
    dpi = min(260 if area == page.rect else 300, int(72*sqrt(PIXELS/area.get_area())))
    if dpi < 40 or max(area.width, area.height)*dpi/72 > 16000:
        raise ValueError("This page is too large for recognition.")
    pix = page.get_pixmap(dpi=dpi, clip=area, annots=False, alpha=False, colorspace=pdf.csRGB)
    from PySide6.QtGui import QImage
    image = QImage(pix.samples_mv,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888)
    return png(image), area, dpi


def photo_regions(page):
    """Displayed photo regions without an existing OCR layer, including inline images."""
    areas = []
    for info in page.get_image_info():
        area = (pdf.Rect(info["bbox"]) * page.rotation_matrix).normalize() & page.rect
        if min(area.width, area.height) >= 12 and not has_words(page, area):
            areas.append(area)
    return areas


def mixed_picture(page, areas):
    """Keep photos in place and mask already selectable text in the OCR input only."""
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtCore import Qt, QRectF
    data, area, dpi = picture(page)
    source = QImage.fromData(data)
    image = QImage(source.size(), QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    try:
        scale = dpi/72
        def pixels(box):
            return QRectF(box.x0*scale, box.y0*scale, box.width*scale, box.height*scale)
        for region in areas:
            rect = pixels(region)
            painter.drawImage(rect, source, rect)
        for word in page.get_text("words"):
            box = (pdf.Rect(word[:4])*page.rotation_matrix).normalize()
            painter.fillRect(pixels(box).adjusted(-1,-1,1,1), Qt.GlobalColor.white)
    finally:
        painter.end()
    return png(image), area, dpi


def backdrop(image, dpi):
    """The background behind the words, each square in its most common color, and the squares that are colored.
    Squares with no one color, such as parts of photos, and white or light gray ones are not colored."""
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QImage, QRegion
    step = max(1, round(SQUARE*dpi/72/TILE))
    small = image.scaled(max(1, image.width()//step), max(1, image.height()//step),
                         Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    small = small.convertToFormat(QImage.Format.Format_RGB888)
    wide, high, line, data = small.width(), small.height(), small.bytesPerLine(), bytes(small.constBits())
    across, down = -(-wide//TILE), -(-high//TILE)
    out, colored = bytearray(across*down*3), QRegion()
    size = TILE*step
    for row in range(down):
        for column in range(across):
            counts = {}
            for y in range(row*TILE, min(high, row*TILE+TILE)):
                start = y*line
                for x in range(column*TILE*3, min(wide, column*TILE+TILE)*3, 3):
                    r, g, b = data[start+x:start+x+3]
                    key = r >> 4, g >> 4, b >> 4
                    found = counts.get(key)
                    if found:
                        found[0] += 1
                    else:
                        counts[key] = [1, r, g, b]
            share, r, g, b = max(counts.values())
            at = (row*across+column)*3
            out[at:at+3] = bytes((r, g, b))
            if (.3*r+.59*g+.11*b < 200 or max(r, g, b)-min(r, g, b) > 60) and share > .5*sum(n[0] for n in counts.values()):
                colored += QRect(column*size, row*size, size, size)
    tiles = QImage(bytes(out), across, down, across*3, QImage.Format.Format_RGB888)
    return tiles.scaled(across*size, down*size, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.FastTransformation).copy(0, 0, image.width(), image.height()), colored


def clear_border_rules(image, dpi):
    """Remove isolated vertical frame fragments from the OCR copy only."""
    from PySide6.QtGui import QImage, QPainter, QColor
    gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
    width, height, stride = gray.width(), gray.height(), gray.bytesPerLine()
    scale = dpi/72
    margin = min(width//9, round(32*scale))
    minimum = max(round(22*scale), min(height//2, round(80*scale)))
    if minimum > height or margin < 3:
        return
    pixels = bytes(gray.constBits())
    run = re.compile(b"[\\x00-\\x99]{%d,}" % minimum)
    strokes = []
    pad = max(1, round(scale*.45))
    gap = max(pad+2, round(scale*1.8))
    for side in (range(margin), range(width-margin, width)):
        for x in side:
            for match in run.finditer(pixels[x::stride]):
                top, bottom = match.span()
                # Require contact with a crop edge or a nearly full-height
                # rule. Leave isolated letters, bars and table content alone.
                if top > gap and bottom < height-gap and bottom-top < .85*height:
                    continue
                neighbors = [pixels[i::stride][top:bottom] for i in (x-gap,x+gap)
                             if 0 <= i < width]
                if neighbors and all(sum(v>165 for v in col) >= .85*len(col) for col in neighbors):
                    strokes.append((x-pad,top,2*pad+1,bottom-top))
                    # A clipped corner can leave a dash after its side is gone.
                    left, right = (0,x+1) if x < margin else (x,width)
                    if right-left >= 5*scale:
                        for y in range(top,bottom):
                            edge = pixels[y*stride+left:y*stride+right]
                            if max(edge) <= 159:
                                strokes.append((left,y-pad,right-left,2*pad+1))
    if strokes:
        paint = QPainter(image)
        try:
            for rectangle in strokes:
                paint.fillRect(*rectangle, QColor(255,255,255))
        finally:
            paint.end()


def clear_edge_bands(image, dpi):
    """Whiten only a solid full-width stripe followed by clear paper in the OCR copy."""
    from PySide6.QtGui import QColor, QPainter
    width, height = image.width(), image.height()
    gap = max(2, round(dpi*2/72))
    limit = min(round(16*dpi/72), height//6)
    if width < dpi or limit < 1:
        return
    # Ignore the last pixel where fractional PDF widths blend into white.
    # A logo, reversed lettering or a connected table frame must stay intact.
    stride = image.bytesPerLine()
    pixels = image.constBits()
    bands = []
    for start, direction in ((0, 1), (height-1, -1)):
        blank = 0
        for i in range(limit+gap):
            at = (start+i*direction)*stride
            row = bytes(pixels[at:at+4*(width-1)])
            if row != row[:4]*(width-1):
                break
            if min(row[:3]) >= 245:
                if i == 0:
                    break
                blank += 1
                if blank == gap:
                    thickness = i+1-gap
                    bands.append((0, 0 if direction == 1 else height-thickness, width, thickness))
                    break
            elif blank:
                break
    del pixels
    if bands:
        painter = QPainter(image)
        for rect in bands:
            painter.fillRect(*rect, QColor("white"))
        painter.end()


def even(data, dpi):
    """Dark words on white, whatever the colors of the words and the background: (width, height, RGB bytes)."""
    from PySide6.QtGui import QImage, QPainter
    image = QImage.fromData(data).convertToFormat(QImage.Format.Format_RGB32)
    if image.isNull():
        raise ValueError("The picture could not be read.")
    # In colored squares each pixel becomes its likeness to the background color, so words of any color
    # come out dark on white. Paper and photos stay as they are.
    clear_edge_bands(image, dpi)
    back, colored = backdrop(image, dpi)
    if not colored.isEmpty():
        Mode = QPainter.CompositionMode
        likeness = image.copy()
        painter = QPainter(likeness)
        painter.setCompositionMode(Mode.CompositionMode_Difference)
        painter.drawImage(0, 0, back.convertToFormat(QImage.Format.Format_RGB32))
        painter.end()
        likeness.invertPixels()
        painter = QPainter(image)
        painter.setClipRegion(colored)
        painter.drawImage(0, 0, likeness)
        painter.end()
    clear_border_rules(image, dpi)
    flat = image.convertToFormat(QImage.Format.Format_RGB888)
    wide, line, bits = flat.width(), flat.bytesPerLine(), bytes(flat.constBits())
    rows = bits if line == wide*3 else b"".join(bits[y*line:y*line+wide*3] for y in range(flat.height()))
    return wide, flat.height(), rows


def read(data, language, dpi, upright=False):
    """The words of a PNG picture as an invisible text layer: PDF bytes.
    With upright, a picture lying on its side or upside down is read the right way up, and the layer
    says how far the page must be turned (see turn_of)."""
    turn = facing(data, language, dpi) if upright else 0
    if turn:
        data = turned(data, turn)
    wide, high, samples = even(data, dpi)
    pix = pdf.Pixmap(pdf.csRGB, wide, high, samples, 0)
    pix.set_dpi(dpi, dpi)
    layer = tidy(pix.pdfocr_tobytes(language=language, tessdata=str(ASSETS)))
    if not turn:
        return layer
    with pdf.open("pdf", layer) as doc:
        doc.set_metadata({**doc.metadata, "keywords": f"turn={turn}"})
        return doc.tobytes()


def turn_of(layer_doc):
    """How far clockwise the page must be turned for a layer that was read the right way up."""
    found = re.fullmatch(r"turn=(90|180|270)", (layer_doc.metadata or {}).get("keywords") or "")
    return int(found.group(1)) if found else 0


# Short words that fill every page of ordinary writing. Letters of a page read sideways or upside
# down rarely make them, so they tell which way up the page is.
ENGLISH = set("""the of to and in is for on that by with you your this from at are be as or an my our we it
not all will please has have was were date name address no its their can may must shall per""".split())
HINDI = "का की के को में है हैं और से पर लिए यह किया जाता कृपया सभी अपना तथा द्वारा नाम पता दिनांक श्री".split()


def common(text):
    """How many of the common short words a text holds. Short words in capitals do not count: specks make them."""
    words = [w for w in re.findall(r"[A-Za-z]+", text) if len(w) >= 2 and not (w.isupper() and len(w) <= 3)]
    deva = "".join(re.findall(r"[\u0900-\u097F]+", text))
    return sum(w.lower() in ENGLISH for w in words)+sum(deva.count(w) for w in HINDI)


def png(image):
    from PySide6.QtCore import QBuffer, QIODevice
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    # A low compression level reduces CPU time without changing any pixels.
    if not image.save(buffer, "PNG", 83):
        raise ValueError("Could not prepare the image for recognition.")
    return bytes(buffer.data())


def turned(data, turn):
    """A PNG picture turned clockwise by 90, 180 or 270 degrees."""
    from PySide6.QtGui import QImage, QTransform
    return png(QImage.fromData(data).transformed(QTransform().rotate(turn)))


def facing(data, language, dpi):
    """How far clockwise a picture of a page must be turned to stand upright: 0, 90, 180 or 270.
    A small copy is read each way; the page turns only when one way clearly reads as real words."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QTransform
    image = QImage.fromData(data)
    if image.isNull():
        return 0
    small = min(dpi, 75)
    if dpi > small:
        image = image.scaledToWidth(max(1, round(image.width()*small/dpi)), Qt.TransformationMode.SmoothTransformation)
    scores = {}
    for turn in (0, 90, 270, 180):
        pix = pdf.Pixmap(png(image.transformed(QTransform().rotate(turn)) if turn else image))
        if pix.alpha:
            pix = pdf.Pixmap(pix, 0)
        pix.set_dpi(small, small)
        with pdf.open("pdf", pix.pdfocr_tobytes(language=language, tessdata=str(ASSETS))) as doc:
            scores[turn] = common(doc[0].get_text())
        if turn == 0 and scores[0] >= 6:
            return 0
    best = max(scores, key=scores.get)
    second = max(score for turn, score in scores.items() if turn != best)
    if best and scores[best] >= 8 and scores[best] >= 3*scores[0]+1 and scores[best] >= 2*second:
        return best
    return 0


def kind(text):
    """(letters, digits, other signs) in a word. Vowel signs and other marks belong to their letter."""
    letters = digits = other = 0
    for c in text:
        group = unicodedata.category(c)
        if group[0] == "L":
            letters += 1
        elif group[0] == "N":
            digits += 1
        elif group[0] != "M" and not c.isspace():
            other += 1
    return letters, digits, other


def junk(word):
    """A word that edges, lines and specks make: mostly signs, or one mark again and again."""
    letters, digits, other = kind(word)
    if any(unicodedata.category(a)[0] == "M" and a == b for a, b in zip(word, word[1:])):
        return True
    return letters+digits == 0 and other >= 2 or len(word) >= 4 and letters+digits < .4*(letters+digits+other)


def tidy(layer):
    """The layer without stray words. A line that keeps no word with two letters or a digit goes as well.
    Words are emptied where they are, so everything else stays in its place."""
    with pdf.open("pdf", layer) as doc:
        page = doc[0]
        changed = False
        for xref in page.get_contents():
            stream = doc.xref_stream(xref).decode("latin-1")
            words, y, block = [], 0, 0
            for found in re.finditer(r"\bBT\b|(-?[\d.]+)\s+(-?[\d.]+)\s+Td\b|<([0-9A-Fa-f]*)>\s*Tj", stream):
                if found.group(0) == "BT":
                    y, block = 0, block+1
                elif found.group(2) is not None:
                    y += float(found.group(2))
                else:
                    code = found.group(3)
                    text = "".join(chr(int(code[i:i+4], 16)) for i in range(0, len(code)-3, 4))
                    words.append(dict(at=found.span(3), text=text, line=(block, round(y, 1))))
            lines = {}
            for word in words:
                word["junk"] = junk(word["text"].strip())
                lines.setdefault(word["line"], []).append(word)
            for line in lines.values():
                kept = [kind(w["text"]) for w in line if not w["junk"]]
                if not any(letters >= 2 or digits for letters, digits, _ in kept):
                    for word in line:
                        word["junk"] = True
            gone = [w["at"] for w in words if w["junk"] and w["text"].strip()]
            for start, end in reversed(gone):
                stream = stream[:start]+stream[end:]
            if gone:
                doc.update_stream(xref, stream.encode("latin-1"))
                changed = True
        return doc.tobytes() if changed else layer


def place(page, layer, area):
    """Put the invisible words of a layer over an area of the page. False when it has no words.
    A layer read from a page lying on its side turns the page upright first."""
    with pdf.open("pdf", layer) as doc:
        sheet = doc[0]
        if not sheet.get_text().strip():
            return False
        turn = turn_of(doc)
        if turn:
            page.set_rotation((page.rotation+turn) % 360)
            area = page.rect
        for image in sheet.get_images():
            sheet.delete_image(image[0])
        page.show_pdf_page(pdf.Rect(area)*page.derotation_matrix, doc, 0, rotate=page.rotation,
                           keep_proportion=False, overlay=False)
    return True


def recognize(page, language, area=None):
    """Read a page, or an area of it, in this process. False when no words were found.
    A whole page lying sideways or upside down is turned upright."""
    upright = area is None
    data, area, dpi = picture(page, area)
    return place(page, read(data, language, dpi, upright), area)


def has_words(page, area):
    """Whether words were already read in an area of the page."""
    turn = page.rotation_matrix
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span.get("alpha", 255) == 0 and span["text"].strip() and (pdf.Rect(span["bbox"])*turn).normalize().intersects(area):
                    return True
    return False


def work(source, language, dpi, output, upright="0"):
    """What a reading process does: read the picture in one file and write the layer to another."""
    layer = read(Path(source).read_bytes(), language, int(dpi), upright == "1")
    Path(output).write_bytes(layer)
    return 0


def command(*arguments):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--read-words", *arguments]
    return [sys.executable, str(Path(__file__).with_name("main.py")), "--read-words", *arguments]


class Readers:
    """Read several pictures at once, each in its own process."""

    def __init__(self, jobs, language, at_once=None, upright=False):
        # Identical scans in this batch can share a layer. Keep no cross-file cache.
        self.waiting, self.copies = [], {}
        seen = {}
        for key,data,dpi in jobs:
            identity = (data,dpi)
            if identity in seen:
                self.copies.setdefault(seen[identity],[]).append(key)
            else:
                seen[identity] = key
                self.waiting.append((key,data,dpi))
        self.language = language
        self.upright = upright          # Whole pages: turn a sideways page upright.
        self.at_once = at_once or max(1, min(4, (os.cpu_count() or 2)//2))
        self.running, self.count = {}, len(self.waiting)
        self.folder = tempfile.TemporaryDirectory(prefix="MH-PDF-reading-", ignore_cleanup_errors=True)

    @property
    def done(self):
        return not self.waiting and not self.running

    def poll(self):
        """Start what can start, and return the finished readings: {key: layer}."""
        while self.waiting and len(self.running) < self.at_once:
            key, data, dpi = self.waiting.pop(0)
            folder = Path(self.folder.name)
            number = self.count-len(self.waiting)
            source, output = folder/f"{number}.png", folder/f"{number}.pdf"
            source.write_bytes(data)
            process = subprocess.Popen(command(str(source), self.language, str(dpi), str(output), "1" if self.upright else "0"),
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.running[key] = process, output
        finished = {}
        for key, (process, output) in list(self.running.items()):
            if process.poll() is None:
                continue
            del self.running[key]
            if process.returncode != 0 or not output.exists():
                self.stop()
                raise ValueError("The words could not be read. Please try again.")
            finished[key] = output.read_bytes()
            for duplicate in self.copies.get(key,()):
                finished[duplicate] = finished[key]
        if self.done:
            self.folder.cleanup()
        return finished

    def stop(self):
        self.waiting.clear()
        for process, _ in self.running.values():
            if process.poll() is None:
                process.kill()
                process.wait()
        self.running.clear()
        self.folder.cleanup()
