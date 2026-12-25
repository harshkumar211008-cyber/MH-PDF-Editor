"""Find straight lines, dotted lines and boxes in the picture of a scanned page.

Works on rows of pixels as bytes, so that Python's own fast search does the work.
All results are in displayed page points.
"""
from bisect import bisect_left
from math import atan2, degrees, radians, tan
from pathlib import Path
import re

import pymupdf as pdf

DPI = 120
UNIT = 72/DPI


def dark(page):
    """The page as bytes: 1 for ink and 0 for paper."""
    pix = page.get_pixmap(dpi=DPI, colorspace=pdf.csGRAY, annots=False)
    total, paper, data = 0, 255, pix.samples
    for value in range(255, -1, -1):
        total += data.count(value)
        if total > len(data)*.4:
            paper = value
            break
    edge = max(40, round(paper*.76))
    data = data.translate(bytes(1 if v < edge else 0 for v in range(256)))
    if pix.stride != pix.width:
        data = b"".join(data[y*pix.stride:y*pix.stride+pix.width] for y in range(pix.height))
    return data, pix.width, pix.height


class Stroke:
    """Runs of ink in neighbouring rows that belong to one line."""
    def __init__(self, a, b, y):
        self.a, self.b, self.area, self.weight = a, b, b-a, (b-a)*y
        self.top = self.low = self.left = self.right = y

    def take(self, other):
        if other.a < self.a:
            self.a, self.left = other.a, other.left
        if other.b > self.b:
            self.b, self.right = other.b, other.right
        self.area, self.weight = self.area+other.area, self.weight+other.weight
        self.top, self.low = min(self.top, other.top), max(self.low, other.low)


def strokes(rows, shortest, slant=.02):
    """Lines along the rows, thin and nearly straight."""
    pattern = re.compile(rb"\x01{%d,}" % shortest)
    done, live = [], []
    for y, row in enumerate(rows):
        for match in pattern.finditer(row):
            fresh = Stroke(*match.span(), y)
            for old in [s for s in live if s.a <= fresh.b+3 and s.b >= fresh.a-3]:
                live.remove(old)
                fresh.take(old)
            live.append(fresh)
        ready = [s for s in live if s.low < y]
        if ready:
            done += ready
            live = [s for s in live if s.low >= y]
    # A thick block is a picture or a filled bar. A long line may lean a little.
    return [s for s in done+live if s.area/(s.b-s.a) <= 6 and s.low-s.top < 6+(s.b-s.a)*slant]


def lean(page):
    """How far the scan is turned, in degrees, judged by its long lines."""
    data, wide, high = dark(page)
    found = [s for s in strokes([data[y*wide:(y+1)*wide] for y in range(high)], 11, .1) if s.b-s.a > wide*.18]
    angles = sorted(degrees(atan2(s.right-s.left, s.b-s.a)) for s in found)
    return angles[len(angles)//2] if angles else lean_of_text(data, wide, high)


def lean_of_text(data, wide, high):
    """The turn at which the lines of text stand out most from the gaps between them."""
    count, step = 24, wide//24
    strips = [[data[y*wide+n*step:y*wide+(n+1)*step].count(1) for y in range(0, high)] for n in range(count)]

    def score(angle):
        moves = [round((n-count/2+.5)*step*tan(radians(angle))) for n in range(count)]
        edge = max(map(abs, moves))
        rows = map(sum, zip(*(strip[edge+move:high-edge+move] for strip, move in zip(strips, moves))))
        return sum(value*value for value in rows)/max(1, high-2*edge)
    coarse = {n/2: score(n/2) for n in range(-12, 13)}
    best = max(coarse, key=coarse.get)
    # Without rows of text, no direction is clearly better than the others.
    if coarse[best] < 1.25*sorted(coarse.values())[len(coarse)//2]:
        return 0
    return max((best+n/10 for n in range(-5, 6)), key=score)


def straighten(page, angle=None):
    """Turn the content of a crooked page upright. The scan itself is not saved again, so nothing gets blurry."""
    angle = lean(page) if angle is None else angle
    if not .15 < abs(angle) < 8:
        return False
    doc, area = page.parent, page.cropbox
    turn = pdf.Matrix(angle)
    # Page space points up, so the same numbers turn the other way there.
    if turn.b*angle < 0:
        turn = pdf.Matrix(-angle)
    low = page.mediabox.y1
    middle = pdf.Point((area.x0+area.x1)/2, low-(area.y0+area.y1)/2+page.mediabox.y0)
    shift = middle-middle*turn
    numbers = " ".join(f"{v:.8f}" for v in (turn.a, turn.b, turn.c, turn.d, shift.x, shift.y))
    contents = page.read_contents()
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, f"q {numbers} cm\n".encode()+contents+b"\nQ")
    page.set_contents(xref)
    return True


def dotted(rows):
    """Rows of small equal dots, as (start, end, y)."""
    pattern, found = re.compile(rb"(?:\x01{1,4}\x00{1,7}){11,}\x01{1,4}"), []
    for y, row in enumerate(rows):
        for match in pattern.finditer(row):
            starts = [m.start() for m in re.finditer(rb"\x01+", match[0])]
            steps = sorted(b-a for a, b in zip(starts, starts[1:]))
            middle = steps[len(steps)//2]
            if middle < 3 or sum(abs(s-middle) <= 1 for s in steps) < len(steps)*.92:
                continue
            a, b = match.span()
            # Letters reach higher than dots do.
            above = b"".join(rows[n][a:b] for n in range(max(0, y-9), max(0, y-3)))
            under = b"".join(row[a:b] for row in rows[y+4:y+10])
            if max(above.count(1), under.count(1)) > len(above)*.02:
                continue
            same = next((f for f in found if abs(f[2]-y) <= 4 and f[0] < b and f[1] > a), None)
            if same:
                same[0], same[1], same[2] = min(a, same[0]), max(b, same[1]), y
            else:
                found.append([a, b, y])
    return found


def lines(page):
    """Lines across, lines down and rows of dots, as rectangles without height or width."""
    data, wide, high = dark(page)
    rows = [data[y*wide:(y+1)*wide] for y in range(high)]
    columns = [data[x::wide] for x in range(wide)]
    plain = lambda found: [(s.a, s.b, s.weight/s.area+.5) for s in found]
    across, down = plain(strokes(rows, 11)), plain(strokes(columns, 9))
    level = sorted((y, a, b) for a, b, y in across)
    upright = sorted((x, a, b) for a, b, x in down)

    def near(group, spot, along, slack=4):
        """Is there a line close to this end point?"""
        i = bisect_left(group, (spot-slack,))
        while i < len(group) and group[i][0] <= spot+slack:
            if group[i][1]-slack <= along <= group[i][2]+slack:
                return True
            i += 1
        return False
    # Short strokes are mostly parts of letters. Real ones touch another line at both ends.
    down = [d for d in down if near(level, d[0], d[2]) and near(level, d[1], d[2])]
    upright = sorted((x, a, b) for a, b, x in down)
    across = [r for r in across if r[1]-r[0] >= 50 or near(upright, r[0], r[2]) and near(upright, r[1], r[2])]
    return ([pdf.Rect(a, y, b, y)*UNIT for a, b, y in across], [pdf.Rect(x, a, x, b)*UNIT for a, b, x in down],
            [pdf.Rect(a, y, b, y)*UNIT for a, b, y in dotted(rows)])


def is_scan(page):
    """A page that is mostly one picture, with no lines or words of its own that can be seen."""
    area = page.rect.get_area()
    big = any((pdf.Rect(i["bbox"]) & page.rect).get_area() > area*.6 for i in page.get_image_info())
    return big and len(page.get_cdrawings()) < 12


def read(page, rules, boxes, dots, language="eng"):
    """The printed words, read from a copy of the page without its lines, dots and small boxes."""
    dpi = min(220, int(72*(9_000_000/page.rect.get_area())**.5))
    # Recognition finds nothing in a gray picture, so it gets a color one.
    pix = page.get_pixmap(dpi=dpi, colorspace=pdf.csRGB, annots=False)
    green = pix.samples[1::3]
    paper = max(range(256), key=green.count)
    scale = dpi/72
    for area in ([r+(-1.3, -1.3, 1.3, 1.3) for r in rules if max(r.width, r.height) > 27]+[b+(-1.6, -1.6, 1.6, 1.6) for b in boxes]+[d+(-2, -2.6, 2, 2.2) for d in dots]):
        pix.set_rect((area*scale).irect & pix.irect, (paper,)*3)
    layer = pix.pdfocr_tobytes(language=language, tessdata=str(Path(__file__).resolve().parent/"assets"))
    with pdf.open("pdf", layer) as doc:
        sheet = doc[0]
        fit = pdf.Matrix(page.rect.width/sheet.rect.width, page.rect.height/sheet.rect.height)
        return [(pdf.Rect(w[:4])*fit, w[4]) for w in sheet.get_text("words")]
