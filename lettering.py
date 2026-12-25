"""Find out how words inside a picture are printed: font, bold, size, color and position.

The text layer over a scan only says which words are there. Its letter size is a technical value
that can be far from what is seen, so everything here is measured on the picture itself.
"""
from base64 import b64decode
from functools import lru_cache
from math import log
from statistics import median
from zlib import decompress
import re

import pymupdf as pdf

import fonts
import screenfont

COMMON = ("arial", "calibri", "timesnewroman", "segoeui", "verdana", "tahoma", "georgia", "couriernew")
OTHERS = ("arialnarrow", "cambria", "candara", "corbel", "constantia", "consolas", "trebuchetms", "garamond", "bookantiqua", "palatinolinotype",
          "centurygothic", "notosans", "opensans", "roboto", "lato", "franklingothicbook", "centuryschoolbook", "bookmanoldstyle")
# Scripts whose letters join. Windows' own text engine shapes them: name -> (font family, matching font for English words).
JOINED = {"nirmala": ("Nirmala UI", "segoeui"), "notoserifdevanagari": ("Noto Serif Devanagari", "timesnewroman")}
SHAPED = re.compile("[\u0590-\u109f]")
UNIT = 100


def plain(name):
    return name[:-4] if name.endswith("bold") else name


@lru_cache(maxsize=None)
def serif_ready():
    """The library's own Hindi font, made available on the screen."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QFontDatabase
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_htmlbox((10, 10, 300, 60), "<p>हिन्दी</p>")
        for entry in page.get_fonts(full=True):
            if "Devanagari" in entry[3]:
                return QFontDatabase.addApplicationFontFromData(QByteArray(doc.extract_font(entry[0])[3])) >= 0
    return False


@lru_cache(maxsize=None)
def pen(name):
    """The Qt font for a name, or None."""
    from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
    if not QGuiApplication.instance():
        raise RuntimeError("Fonts can only be used while the app is running.")
    if plain(name) not in JOINED:
        font = QFont(screenfont.family(face(name)) or "Arial")
        font.setPixelSize(UNIT)
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        return font
    if name == "notoserifdevanagaribold" or name == "notoserifdevanagari" and not serif_ready():
        return None
    family = JOINED[plain(name)][0]
    if family not in QFontDatabase.families():
        return None
    font = QFont(family)
    font.setPixelSize(UNIT)
    font.setBold(name.endswith("bold"))
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


@lru_cache(maxsize=2000)
def outline(name, word):
    """(shape of a word, its width) at size UNIT."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetricsF, QPainterPath
    path = QPainterPath()
    path.addText(0, 0, pen(name), word)
    path.setFillRule(Qt.FillRule.WindingFill)
    return path, QFontMetricsF(pen(name)).horizontalAdvance(word)


def exists(name):
    return bool(pen(name) if plain(name) in JOINED else face(name))


def covers(name, text):
    if plain(name) not in JOINED:
        return fonts.covers(face(name), text)
    from PySide6.QtGui import QFontMetricsF
    shown = QFontMetricsF(pen(name))
    return all(c.isspace() or c in "\u200c\u200d" or shown.inFontUcs4(ord(c)) for c in text if SHAPED.match(c))


@lru_cache(maxsize=None)
def face(name):
    path = fonts.installed().get(name)
    try:
        return pdf.Font(fontfile=path) if path else None
    except Exception:
        return None


@lru_cache(maxsize=20000)
def letter(name, char):
    """(width, empty space on the left, empty space on the right) of one letter at size 1."""
    font = face(name)
    wide = font.glyph_advance(ord(char))
    # The library's own box for a letter is that of the whole font, so the outline is measured.
    path = pdf.mupdf.fz_outline_glyph(font.this, font.has_glyph(ord(char)), pdf.mupdf.fz_scale(1000, 1000))
    box = pdf.mupdf.fz_bound_path(path, pdf.mupdf.FzStrokeState(), pdf.mupdf.FzMatrix()) if path.m_internal else None
    return (wide, box.x0/1000, wide-box.x1/1000) if box and box.x1 > box.x0 else (wide, 0, 0)


def measure(name, word):
    """(width, left space, width of the ink) at size 1."""
    if plain(name) in JOINED:
        path, wide = outline(name, word)
        box = path.boundingRect()
        return wide/UNIT, box.x()/UNIT, max(.05, box.width()/UNIT)
    parts = [letter(name, c) for c in word]
    wide = sum(p[0] for p in parts)
    return wide, parts[0][1], max(.05, wide-parts[0][1]-parts[-1][2])


def typical(pairs):
    """The middle value, where [(value, length of the word)] gives long words more say. One wrong word changes nothing."""
    pairs = sorted(pairs)
    half = sum(n for _, n in pairs)/2
    for value, length in pairs:
        half -= length
        if half <= 0:
            return value
    return pairs[-1][0]


def difference(a, b, wide, high):
    """Sum of the differences between two gray pictures."""
    from PySide6.QtGui import QImage, QPainter
    first, second = (QImage(data, wide, high, wide, QImage.Format.Format_Grayscale8) for data in (a, b))
    result = first.convertToFormat(QImage.Format.Format_RGB32)
    painter = QPainter(result)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    painter.drawImage(0, 0, second)
    painter.end()
    return sum(bytes(result.constBits())[0::4])


def unruled(layer, wide, high, paper):
    """The pixels without straight lines across the whole picture, such as the frame around a text."""
    table = bytes(int(abs(v-paper) > 25) for v in range(256))
    marks, clean = layer.translate(table), bytearray(layer)
    for y in range(high):
        if sum(marks[y*wide:(y+1)*wide]) > wide*.88:
            clean[y*wide:(y+1)*wide] = bytes([paper])*wide
    for x in range(wide):
        if sum(marks[x::wide]) > high*.95:
            clean[x::wide] = bytes([paper])*high
    return bytes(clean)


def resolution(page, x, y):
    """Pixels per point of the picture at this place."""
    found = [info["width"]/max(1, pdf.Rect(info["bbox"]).width) for info in page.get_image_info()
             if (pdf.Rect(info["bbox"])*page.rotation_matrix).normalize().contains(pdf.Point(x, y))]
    return max(1.2, max(found)) if found else 6


def printed(words, wide, high, zoom, base, size, left, name):
    """The words in one font as dark rows of pixels, each word as wide as in the picture. left and wide are in points."""
    if plain(name) in JOINED:
        return painted(words, wide, high, zoom, base, size, left, name)
    font = face(name)
    with pdf.open() as scratch:
        page = scratch.new_page(width=wide+20, height=high+20)
        writer = pdf.TextWriter(page.rect)
        for word, x, width in words:
            _, space, ink = measure(name, word)
            fitting = max(size*.88, min(size*1.12, width/ink))
            writer.append((x-left-space*fitting, base), word, font=font, fontsize=fitting)
        writer.write_text(page)
        shape = page.get_pixmap(matrix=pdf.Matrix(zoom, zoom), clip=pdf.Rect(0, 0, wide+1, high), alpha=False, colorspace=pdf.csGRAY)
    data, turned = shape.samples, bytes(255-v for v in range(256))
    pixels = round(wide*zoom)
    return [data[y*shape.stride:y*shape.stride+shape.width].translate(turned)[:pixels].ljust(pixels, b"\0") for y in range(shape.height)]


def painted(words, wide, high, zoom, base, size, left, name):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    image = QImage(max(1, round(wide*zoom)), max(1, round(high*zoom)), QImage.Format.Format_Grayscale8)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for word, x, width in words:
        _, space, ink = measure(name, word)
        fitting = max(size*.88, min(size*1.12, width/ink))
        painter.save()
        painter.translate((x-left-space*fitting)*zoom, base*zoom)
        painter.scale(fitting*zoom/UNIT, fitting*zoom/UNIT)
        painter.fillPath(outline(name, word)[0], Qt.GlobalColor.white)
        painter.restore()
    painter.end()
    data, line = bytes(image.constBits()), image.bytesPerLine()
    return [data[y*line:y*line+image.width()] for y in range(image.height())]


def locate(page, words, size, names):
    """The height at which the words really stand.

    The text layer can point at the line below, so the words are compared with every row around that place.
    """
    y = median(c["y"] for w in words for c in w[2])
    x0, x1 = words[0][1].x0, words[-1][1].x1
    name = names[0]
    zoom = max(.5, min(4, 16/size, 1000/max(1, x1-x0), resolution(page, (x0+x1)/2, y-size*.3)))
    clip = pdf.Rect(x0-size*.5, y-3.4*size, x1+size*.5, y+1.6*size) & page.rect
    pix = page.get_pixmap(matrix=pdf.Matrix(zoom, zoom), clip=clip, annots=False, alpha=False, colorspace=pdf.csGRAY)
    data = pix.samples
    paper = sorted(data[::7])[len(data[::7])//2]
    data = unruled(b"".join(data[n*pix.stride:n*pix.stride+pix.width] for n in range(pix.height)), pix.width, pix.height, paper)
    far = max(40, max(abs(v-paper) for v in set(data)))
    table = bytes(min(255, abs(v-paper)*255//far) for v in range(256))
    rows = [data[n*pix.width:(n+1)*pix.width].translate(table) for n in range(pix.height)]
    base = size*1.5
    usual = typical([(w[1].width/measure(name, w[0])[2], len(w[0])) for w in words])
    mine = printed([(w[0], w[1].x0, w[1].width) for w in words], pix.width/zoom, size*2.2, zoom, base, usual, pix.x/zoom, name)
    inked = [n for n, row in enumerate(mine) if any(row)]
    if not inked:
        return y
    first, last = inked[0], inked[-1]+1
    here = b"".join(row.ljust(pix.width, b"\0")[:pix.width] for row in mine[first:last])
    total, best = sum(here), None
    for top in range(0, len(rows)-(last-first)+1):
        there = b"".join(rows[top:top+last-first])
        found = (top+pix.y-first)/zoom+base
        wrong = difference(here, there, pix.width, last-first)/max(1, total+sum(there))+.015*abs(found-y+size*.4)/size
        if best is None or wrong < best[0]:
            best = wrong, found
    return best[1] if best else y


class Picture:
    """The part of a page around one line, with each word as dark ink on white paper."""
    def __init__(self, page, words, names):
        self.words = words
        self.size = typical([(w[1].width/measure(names[0], w[0])[2], len(w[0])) for w in words])
        size = self.size = min(400, max(2, self.size))
        x0, x1 = words[0][1].x0, words[-1][1].x1
        self.y = locate(page, words, size, names)
        clip = pdf.Rect(x0-size*.5, self.y-1.7*size, x1+size*.5, self.y+size) & page.rect
        # Compared at the resolution of the picture itself. Enlarged, its blur would look like bold.
        self.zoom = max(.5, min(6, 28/size, 1800/max(1, x1-x0), resolution(page, (x0+x1)/2, self.y-size*.3)))
        pix = page.get_pixmap(matrix=pdf.Matrix(self.zoom, self.zoom), clip=clip, annots=False, alpha=False, colorspace=pdf.csRGB)
        self.left, self.top, self.wide, self.high = pix.x, pix.y, pix.width, pix.height
        data = pix.samples
        layers = [data[n::3] for n in range(3)]
        self.paper = tuple(sorted(layer[::5])[len(layer[::5])//2] for layer in layers)
        layers = [unruled(layer, self.wide, self.high, paper) for layer, paper in zip(layers, self.paper)]
        self.dark, self.ink, self.columns, self.box, spots = [], [], [], [], []
        band = range(max(0, round((self.y-size*.8)*self.zoom)-self.top), min(self.high, round((self.y+size*.22)*self.zoom)-self.top))
        for n, (_, box, _) in enumerate(words):
            before = words[n-1][1].x1 if n else x0-size
            after = words[n+1][1].x0 if n+1 < len(words) else x1+size
            a = max(0, round(max(box.x0-size*.15, (before+box.x0)/2)*self.zoom)-self.left)
            b = min(self.wide, max(a+2, round(min(box.x1+size*.15, (after+box.x1)/2)*self.zoom)-self.left))
            points = [tuple(layer[y*self.wide+x] for layer in layers) for y in band for x in range(a, b)]
            away = lambda p: sum(abs(p[i]-self.paper[i]) for i in range(3))
            strong = sorted(points, key=away)[-max(6, len(points)//40):]
            ink = tuple(int(median(p[i] for p in strong)) for i in range(3)) if strong else self.paper
            spots.append((a, b, ink, away(ink)))
        best = max(spots, key=lambda spot: spot[3])
        if best[3] < 60:
            raise ValueError("The words in this scan are too faint to match.")
        for a, b, ink, strength in spots:
            if strength < 60:
                ink = best[2]       # A faint mark, such as a comma, is read like the words beside it.
            use = max(range(3), key=lambda i: abs(ink[i]-self.paper[i]))
            light, full = self.paper[use], self.paper[use]-ink[use]
            table = bytes(max(0, min(255, round((light-v)/full*255))) for v in range(256))
            rows = [layers[use][y*self.wide+a:y*self.wide+b].translate(table) for y in range(self.high)]
            sums = [sum(rows[y][x] for y in band) for x in range(b-a)]
            inked = [x for x, value in enumerate(sums) if value > 110]
            first, last = 0, b-a
            if len(inked) > 2:
                # The outer columns are only partly covered by ink.
                first = inked[0]+1-min(1, sums[inked[0]]/max(1, sums[inked[0]+1]))
                last = inked[-1]+min(1, sums[inked[-1]]/max(1, sums[inked[-1]-1]))
            self.dark.append(rows)
            self.ink.append(ink)
            self.columns.append((a, b))
            self.box.append(((self.left+a+first)/self.zoom, (self.left+a+last)/self.zoom))
        self.widths = [max(.3, b-a) for a, b in self.box]
        self.profile = [sum(sum(rows[y]) for rows in self.dark) for y in range(self.high)]

    def ranking(self, name):
        """How well the widths of the words fit a font. Lower is better."""
        inks = [measure(name, w[0])[2] for w in self.words]
        size = typical([(w/i, len(word[0])) for w, i, word in zip(self.widths, inks, self.words)])
        # A bullet that was read as a letter must not count for much.
        parts = [(min(.3, abs(w-i*size)/w), len(word[0])) for w, i, word in zip(self.widths, inks, self.words)]
        return sum(p*n for p, n in parts)/sum(n for _, n in parts), size

    def test(self, name):
        """(score of each word, baseline, how dark each word gets, how far the amount of ink is off) for one font, printed over the same place."""
        usual, high = self.ranking(name)[1], self.high/self.zoom
        base = high*.63
        rows = printed([(w[0], left, wide) for w, wide, (left, _) in zip(self.words, self.widths, self.box)], self.wide/self.zoom, high, self.zoom,
                       base, usual, self.left/self.zoom, name)
        inked = [y for y, row in enumerate(rows) if any(row)]
        if not inked:
            return None
        first, last = max(0, inked[0]-2), min(len(rows), inked[-1]+3)
        mine = [sum(sum(rows[y][a:b]) for a, b in self.columns) for y in range(first, last)]
        aim, reach = round((self.y-self.top/self.zoom-base)*self.zoom), max(2, round(self.size*self.zoom*.25))
        def gap(move):
            return sum(abs(value-(self.profile[y+move] if 0 <= y+move < self.high else 0)) for y, value in enumerate(mine, first))
        move = min(range(aim-reach, aim+reach+1), key=lambda m: (gap(m), abs(m-aim)))
        around = [gap(move+n) for n in (-1, 0, 1)]
        bend = around[0]-2*around[1]+around[2]
        part = max(-.5, min(.5, (around[0]-around[2])/(2*bend))) if bend > 0 else 0
        scores, strength, weight = [], [], []
        for (a, b), dark in zip(self.columns, self.dark):
            there = b"".join(dark[y+move] if 0 <= y+move < self.high else bytes(b-a) for y in range(first, last))
            here = b"".join(rows[y][a:b] for y in range(first, last))
            # Thin letters never get fully dark in a coarse picture. Both sides are judged alike.
            strong = sorted(here)[-max(6, len(here)//55):]
            power = max(.35, strong[len(strong)//2]/255)
            strength.append(power)
            here = here.translate(bytes(min(255, round(v/power)) for v in range(256)))
            weight.append(log(max(1, sum(there))/max(1, sum(here))))
            scores.append(difference(here, there, b-a, last-first)/max(1, sum(here)+sum(there)))
        return scores, base+(move+part+self.top)/self.zoom, strength, weight


def steady(costs, lengths, change=.3):
    """Regular (0) or bold (1) for each word. Switching has a price, so one unclear word doesn't stand out."""
    best = [(0, []), (0, [])]
    for pair, length in zip(costs, lengths):
        best = [min(((total+(change if k != way else 0), path) for k, (total, path) in enumerate(best)), key=lambda t: t[0]) for way in (0, 1)]
        best = [(total+pair[way]*min(length, 8), path+[way]) for way, (total, path) in enumerate(best)]
    return min(best, key=lambda t: t[0])[1]


def look(page, words):
    """How a line in a picture is printed.

    Returns paper, size, y (baseline), top, bottom and for each word its font, size, ink, x and the extra space per letter.
    """
    groups = [[n for n, w in enumerate(words) if bool(SHAPED.search(w[0])) == shaped] for shaped in (False, True)]
    found, problem = {}, None
    for shaped, group in enumerate(groups):
        if group:
            try:
                found[shaped] = look_alike(page, [words[n] for n in group], tuple(JOINED) if shaped else COMMON+OTHERS)
            except ValueError as exc:
                problem = exc
    if not found:
        raise problem
    # The words with the most letters decide for the line.
    main = found[max(found, key=lambda shaped: sum(len(words[n][0]) for n in groups[shaped]))]
    result = [None]*len(words)
    for shaped, group in enumerate(groups):
        for place, n in enumerate(group):
            if shaped in found:
                result[n] = found[shaped]["words"][place]
            else:
                name, size = ("nirmala" if exists("nirmala") else "notoserifdevanagari") if shaped else "arial", main["size"]
                result[n] = dict(font=None if shaped else face(name), name=name, bold=False, size=size, ink=main["words"][0]["ink"], x=words[n][1].x0, extra=0,
                                 wide=measure(name, words[n][0])[0]*size)
    # Vowel signs stand higher and lower than Latin letters.
    size, y = main["size"], main["y"]
    top, bottom = (y-size*.98, y+size*.4) if groups[1] else (y-size*.78, y+size*.24)
    return {**main, "words": result, "top": top, "bottom": bottom, "score": max(part["score"] for part in found.values()) if len(found) == 1 or not problem else 1}


def look_alike(page, words, names):
    """The same for words of one kind of script."""
    text = "".join(w[0] for w in words)
    able = [name for name in names if exists(name) and covers(name, text)]
    if not able:
        raise ValueError("No installed font matches this scanned text.")
    seen = Picture(page, words, able)
    order = sorted(able, key=lambda name: min(seen.ranking(n)[0] for n in (name, name+"bold") if exists(n))+(0 if name in COMMON or name in JOINED else .01))
    best = None
    for name in order[:9 if len(words) > 2 else 14]:
        tried = {n: seen.test(n) for n in (name, name+"bold") if exists(n)}
        tried = {n: t for n, t in tried.items() if t}
        if not tried:
            continue
        score = sum(min(t[0][n] for t in tried.values())*len(w[0]) for n, w in enumerate(words))/len(text)*(1 if name in COMMON or name in JOINED else 1.04)
        if best is None or score < best[0]:
            best = score, name, tried
    if not best:
        raise ValueError("No installed font matches this scanned text.")
    score, name, tried = best
    both = [tried.get(n) or next(iter(tried.values())) for n in (name, name+"bold")]
    costs, change = [(both[0][0][n], both[1][0][n]) for n in range(len(words))], .3
    if name in JOINED and len(tried) > 1:
        # The exact Hindi font is rarely installed, and thick letters overlap more of any print. The amount of ink decides:
        # 0 is as much as regular letters have, 1 as much as bold ones.
        ink = [t[0]/max(.01, t[0]-t[1]) for t in zip(both[0][3], both[1][3])]
        costs, change = [(max(0, min(1, v)), 1.25-max(0, min(1, v))) for v in ink], 2
    heavy = steady(costs, [len(w[0]) for w in words], change) if len(tried) > 1 else [int(name not in tried)]*len(words)
    names = [name+"bold" if h else name for h in heavy]
    # Long words say most about the size.
    size = typical([(wide/measure(n, w[0])[2], len(w[0])) for n, w, wide in zip(names, words, seen.widths)])
    y = both[max(set(heavy), key=heavy.count)][1]
    inks = [tuple(max(0, min(255, round(seen.paper[i]+(ink[i]-seen.paper[i])/both[h][2][n]))) for i in range(3)) for n, (ink, h) in enumerate(zip(seen.ink, heavy))]
    main = max(inks, key=lambda ink: sum(len(w[0]) for w, other in zip(words, inks) if sum(abs(a-b) for a, b in zip(ink, other)) < 90))
    result = []
    for n, (w, ink, (left, right)) in enumerate(zip(words, inks, seen.box)):
        wide, space, inked = measure(names[n], w[0])
        near = sum(abs(a-b) for a, b in zip(ink, main)) < 90
        extra = max(-.06*size, min(.06*size, (right-left-inked*size)/max(1, len(w[0])-1)))
        joined = plain(names[n]) in JOINED
        if joined:
            extra = 0       # Extra space would tear the line on top of the letters.
        result.append(dict(error=both[heavy[n]][0][n], ink_weight=both[heavy[n]][3][n], font=None if joined else face(names[n]), name=names[n], size=size, bold=bool(heavy[n]), ink=main if near else ink, x=left-space*size, extra=extra, wide=wide*size+extra*len(w[0])))
    return dict(paper=seen.paper, size=size, y=y, top=y-size*.78, bottom=y+size*.24, words=result, score=score)


# Printing the new words. They are drawn as shapes, with invisible text that a search and the next change can read.
# So a line stays one line, and no font of several hundred kilobytes is added for a single word.

LAYER = "MHScanText"
# A font of 572 bytes in which every letter is an empty box, as text layers over scans use (from Tesseract, Apache licence 2.0).
EMPTY = ("eNpjYGRgYOBiaGBgZlDwD9Y3Crt3YgoDA6MGUDQhOTexAChnAuRPAPLl0nMq00SVHFWA/B1AvkRGamIKd8XHVCB7DRCbZQAFeJhYmIDsJ0CskpFbUsHCAAKM"
         "HUCCIyc/OZGBB8zfACTYchMrChhYGFiBfA4gXyEvMTf102uxW0D+BSDfuyC/uISBEQgZmGRA8iAWCG+YUigQz2/zlYWdA2z6+Vl/8kD0lcPLP4FoFgawuAADEwME"
         "APVwMPz/D5KByINNQgZMYBEmoBQjTAcaYAaHAisDDsAKcSgW4O7v787gADEV5AaQwgZUJVCNLMhuYWAQAdkJptmAsYAMeGB6wD4FqjJUFFRkYfgD8TczgxbEvUBH"
         "icFNZ2XgBvKYGRhZOKHiYQypDEUMxQyZDPkMecDQNWTQYzAISy0qzszPUzDUM0APBQzvAQCASzme")


def layer_font(doc, page):
    """A font without shapes for the invisible words. Each letter is stored as its Unicode number."""
    known = next((x[0] for x in page.get_fonts(full=True) if x[3] == LAYER), 0)
    if not known:
        codes = doc.get_new_xref()
        doc.update_object(codes, "<<>>")
        doc.update_stream(codes, b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Adobe-Identity-UCS def /CMapType 2 def "
                          b"1 begincodespacerange <0000> <ffff> endcodespacerange 1 beginbfrange <0000> <ffff> <0000> endbfrange endcmap end end")
        shapes, boxes, about, child, known = (doc.get_new_xref() for _ in range(5))
        data = decompress(b64decode(EMPTY))
        for xref, stream, facts in ((shapes, data, f"<</Length1 {len(data)}>>"), (boxes, b"\0\1"*65536, "<<>>")):
            doc.update_object(xref, facts)
            doc.update_stream(xref, stream)
        doc.update_object(about, f"<</Type/FontDescriptor/FontFile2 {shapes} 0 R/FontName/{LAYER}/Flags 5/FontBBox[0 0 500 1000]/ItalicAngle 0/Ascent 1000/Descent -1/CapHeight 1000/StemV 80>>")
        doc.update_object(child, f"<</Type/Font/Subtype/CIDFontType2/BaseFont/{LAYER}/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
                          f"/FontDescriptor {about} 0 R/DW 500/CIDToGIDMap {boxes} 0 R>>")
        doc.update_object(known, f"<</Type/Font/Subtype/Type0/BaseFont/{LAYER}/Encoding/Identity-H/DescendantFonts[{child} 0 R]/ToUnicode {codes} 0 R>>")
    return known


def resource(doc, page, kind, name, xref):
    """Add something to the resources of a page, wherever they are stored."""
    at = page.xref
    while doc.xref_get_key(at, "Resources")[0] == "null" and doc.xref_get_key(at, "Parent")[0] == "xref":
        at = int(doc.xref_get_key(at, "Parent")[1].split()[0])
    if doc.xref_get_key(at, "Resources")[0] == "null":
        at = page.xref
        doc.xref_set_key(at, "Resources", "<<>>")
    way = "Resources"
    for part in (None, kind):
        if part:
            way = f"{way}/{part}" if way else part
            if doc.xref_get_key(at, way)[0] == "null":
                doc.xref_set_key(at, way, "<<>>")
        found, value = doc.xref_get_key(at, way)
        if found == "xref":
            at, way = int(value.split()[0]), ""
    doc.xref_set_key(at, f"{way}/{name}" if way else name, f"{xref} 0 R")


def hidden(x, y, word, wide, tall):
    """The command that writes an invisible word, as wide as the visible one."""
    letters = [c for c in word if ord(c) < 0x10000] or [" "]
    return f"BT 3 Tr /{LAYER} 1 Tf {wide/len(letters)/.5:.4f} 0 0 {-tall:.4f} {x:.3f} {y:.3f} Tm <{''.join(f'{ord(c):04x}' for c in letters)}0020> Tj ET"


def write(page, commands):
    """Add drawing commands that count in displayed points, from the top left."""
    doc = page.parent
    resource(doc, page, "Font", LAYER, layer_font(doc, page))
    place = page.derotation_matrix*~page.transformation_matrix
    page.wrap_contents()
    pdf.TOOLS._insert_contents(page, "\n".join(["q", " ".join(f"{v:.5f}" for v in place), "cm", *commands, "Q"]).encode(), 1)


def hide_words(page, words):
    """Invisible words over a picture, for searching and copying: [(x, y, word, width, height)]."""
    if words:
        write(page, [hidden(*word) for word in words])


def scan_patch(page, cover, paper, parts, ink_weight=0):
    """Render fitted words together. Only remove ink within the original cover."""
    if min(paper) > 244 or not page.rect.contains(cover):
        return None
    zoom = min(5, max(2, resolution(page, cover.x0, cover.y0)))
    frame = pdf.Rect(cover)
    inks, widths, stops = [], [], []
    for x, y, word, name, size, color in parts:
        ink = tuple(color >> shift & 255 for shift in (16, 8, 0))
        if sum(paper)-sum(ink) < 150:
            return None
        shape, advance = outline(name, word)
        box = shape.boundingRect()
        scale = size/UNIT
        bounds = pdf.Rect(x+box.left()*scale, y+box.top()*scale,
                          x+box.right()*scale, y+box.bottom()*scale)
        frame |= bounds + (-1/zoom, -1/zoom, 1/zoom, 1/zoom)
        inks.append(ink)
        widths.append(advance*scale)
        stops.append(x)
    if not page.rect.contains(frame) or frame.get_area()*zoom**2 > 120000 or min(frame.width, frame.height)*zoom < 6:
        return None
    size = max((part[4] for part in parts), default=cover.height)
    # Sample strips on both sides of the baseline. Exclude rules and ink.
    pad = max(2, size*.35)
    region = (frame + (-1, -pad, 1, pad)) & page.rect
    tile = page.get_pixmap(clip=region, matrix=pdf.Matrix(zoom, zoom), annots=False)
    pixels = tile.samples
    def rgb(i, j):
        pos = (j*tile.width+i)*3
        return pixels[pos:pos+3]

    # Render the actual fitted outline, then filter its coverage at scan scale.
    with pdf.open() as doc:
        temp = doc.new_page(width=frame.width, height=frame.height)
        print_words(temp, [(x-frame.x0, y-frame.y0, word, name, size, 0)
                           for x,y,word,name,size,color in parts])
        # Match the full outline to the final pixel grid. Rounding the
        # rendered page up on just one side shifts small vowel signs.
        sx = round(frame.width*zoom)/frame.width
        sy = round(frame.height*zoom)/frame.height
        mask = temp.get_pixmap(matrix=pdf.Matrix(sx, sy), colorspace=pdf.csGRAY)
        w, h, gray = mask.width, mask.height, mask.samples
    top = round(frame.y0*zoom)-tile.y
    bottom = round(frame.y1*zoom)-tile.y
    left = round(frame.x0*zoom)-tile.x
    columns = [min(tile.width-1, max(0, left+i)) for i in range(w)]
    def sample(col, band):
        samples = [rgb(col, j) for j in band]
        clean = [v for v in samples if max(abs(a-b) for a,b in zip(v, paper)) <= 26]
        if not clean:
            return None
        # On closely spaced rows a neighboring descender can enter the strip.
        # Use the lighter half of the clean samples to exclude faded ink.
        clean.sort(key=sum)
        return tuple(median(channel) for channel in zip(*clean[len(clean)//2:]))

    # Use only unprinted strips to rebuild the original word area. Reusing
    # faint pixels there leaves letter outlines when a long line gets shorter.
    above, below = [], []
    for col in columns:
        upper = sample(col, range(top))
        lower = sample(col, range(bottom, tile.height))
        above.append(upper or lower or paper)
        below.append(lower or upper or paper)
    # Smooth across columns so isolated edge pixels cannot form vertical
    # streaks. Keep local texture from the two strips at reduced contrast.
    def smooth(row):
        radius = max(2, round(zoom*1.5))
        return [tuple(median(ch) for ch in zip(*row[max(0,k-radius):k+radius+1]))
                for k in range(len(row))]
    above, below = smooth(above), smooth(below)
    from bisect import bisect_right
    # The font fitter measures log(scan ink / fitted ink). Adjust only
    # partially covered edge pixels, keeping solid strokes the original color.
    exponent = max(.78, min(1.42, 1-ink_weight*1.7))
    centers = [frame.x0+(i+.5)*frame.width/w for i in range(w)]
    colors = [inks[max(0, bisect_right(stops, cx)-1)] if inks else paper for cx in centers]
    result = bytearray()
    for j in range(h):
        weight = (j+.5)/h
        for i, col in enumerate(columns):
            pos = j*w+i
            # Tent filter, with white beyond the mask edges.
            alpha = sum((255-gray[pos+dy*w+dx])*wx*wy
                        for dy,wy in ((-1,1),(0,2),(1,1)) if 0 <= j+dy < h
                        for dx,wx in ((-1,1),(0,2),(1,1)) if 0 <= i+dx < w)/4080
            alpha = alpha**exponent
            base = rgb(col, min(tile.height-1, top+j))
            ink = colors[i]
            inside = cover.contains(pdf.Point(centers[i], frame.y0+weight*frame.height))
            if inside:
                original = base
                base = [a+(b-a)*weight for a,b in zip(above[i],below[i])]
                band = top if weight < .5 else tile.height-bottom
                if band > 0:
                    # Reflect the strips in alternating directions at each fold.
                    step = (j if weight < .5 else h-1-j) % (2*band)
                    offset = min(step, 2*band-1-step)
                    source = rgb(col, top-1-offset if weight < .5 else bottom+offset)
                    if max(abs(a-b) for a,b in zip(source,base)) <= 10:
                        base = [v+.45*(s-v) for s,v in zip(source,base)]
                # Preserve the local paper grain in clear areas. Taper the
                # contribution to zero at the first sign of a letter edge.
                delta = max(abs(s-v) for s,v in zip(original,base))
                keep = max(0, 1-(delta/9)**2)
                base = [v+(s-v)*keep for s,v in zip(original,base)]
            result.extend(round(bg+(fg-bg)*alpha) for bg,fg in zip(base,ink))
    return pdf.Pixmap(pdf.csRGB, w, h, bytes(result), False), widths, frame


def print_words(page, parts, line=None):
    """Draw words: [(x, y, word, name, size, color)] in displayed points.

    line=(height, size) of the text layer beside them, so that old and new words read as one line.
    """
    from PySide6.QtGui import QPainterPath
    if not parts:
        return
    kinds, out = QPainterPath.ElementType, []
    for x, y, word, name, size, color in parts:
        path, wide = outline(name, word)
        scale = size/UNIT
        at = lambda e: f"{x+e.x*scale:.3f} {y+e.y*scale:.3f}"
        out.append(" ".join(f"{(color >> shift & 255)/255:.3f}" for shift in (16, 8, 0))+" rg")
        n = 0
        while n < path.elementCount():
            part = path.elementAt(n)
            if part.type == kinds.CurveToElement:
                out.append(" ".join(at(path.elementAt(n+k)) for k in range(3))+" c")
                n += 2
            else:
                out.append(at(part)+(" m" if part.type == kinds.MoveToElement else " l"))
            n += 1
        out.append("f")
        low, tall = line or (y, size)
        out.append(hidden(x, low, word, wide*scale, tall))
    write(page, out)
