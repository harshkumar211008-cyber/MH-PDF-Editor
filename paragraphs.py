"""Edit page text a line or a whole paragraph at a time, keeping fonts, styles and alignment.

Positions are displayed page points. Text over a scan is handled as separate lines, because
there the visible letters are part of a picture and the selectable text is an invisible layer.
"""
from collections import Counter
from difflib import SequenceMatcher
from html import escape
from statistics import median
import re

import pymupdf as pdf
import redaction

import fonts
import joined
import lettering
import screenfont
from document import FONTS

SHAPED = re.compile("[\u0590-\u109f]")
SPACED = re.compile(f"[{joined.LETTERS}][ \xa0][{joined.LETTERS}]")
STRAY = re.compile("[\x01-\x08\u0100-\u02ff\ue000-\uf8ff\ufffd]")
BULLET = re.compile(r"^\s*([•●▪■◦‣–—*-]|\(?\w{1,3}[.)])\s")


class NoRoom(ValueError):
    pass


class Unsafe(ValueError):
    pass


DRAWN = pdf.TEXT_IGNORE_ACTUALTEXT | pdf.TEXT_INHIBIT_SPACES


def raw(page, extra=0):
    """Every character on the page with its style, without annotations and form fields.

    With DRAWN, the shapes themselves are listed instead of the letters stored beside them.
    """
    turn = page.rotation
    if turn:
        page.set_rotation(0)
    try:
        flags = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES | extra
        return pdf.TextPage(page.get_displaylist(annots=0).get_textpage(flags)).extractRAWDICT()["blocks"]
    finally:
        if turn:
            page.set_rotation(turn)


def together(a, b):
    """Two letters of one Hindi-type word. Its joined shapes leave gaps where the file names no letter."""
    return bool(joined.JOINED.match(a["c"]) and joined.JOINED.match(b["c"]))


def shapes(page):
    """[(x, y, box on screen, box in the file, is it a space)] of every drawn letter shape."""
    turn = page.rotation_matrix
    return [(*(pdf.Point(c["origin"])*turn), (pdf.Rect(c["bbox"])*turn).normalize(), pdf.Rect(c["bbox"]), not c["c"].strip("\xa0 "))
            for block in raw(page, DRAWN) for line in block.get("lines", []) for span in line["spans"] for c in span["chars"]]


def fill(chars, drawn):
    """Make Hindi-type words as wide as they are drawn. Some of their shapes belong to no single letter."""
    n = 0
    while n < len(chars):
        end = n+1
        while end < len(chars) and together(chars[end-1], chars[end]):
            end += 1
        if joined.JOINED.match(chars[n]["c"]):
            size, first, last = chars[n]["style"]["size"], chars[n], chars[end-1]
            low = chars[n-1]["x"]+.01 if n else float("-inf")
            high = chars[end]["x"]-.01 if end < len(chars) else float("inf")
            line = [s for s in drawn if abs(s[1]-first["y"]) < size*.5 and low < s[0] < high]
            # The shapes of a word touch each other, up to the next space.
            for x, y, box, own, space in line:
                if x < first["x"]-.1:
                    continue
                if space or x > last["x1"]+size*.5:
                    break
                if box.x1 > last["x1"]:
                    last["x1"], last["raw"] = box.x1, last["raw"] | own
            for x, y, box, own, space in reversed(line):
                if x > first["x"]-.1:
                    continue
                if space or box.x1 < first["x0"]-size*.5:
                    break
                if box.x0 < first["x0"]:
                    first["x0"], first["raw"] = box.x0, first["raw"] | own
        n = end


def once(chars):
    """Drop letters that the reader lists twice at the end of a joined shape. The copies take no room."""
    n = 1
    while n < len(chars):
        a, b = chars[n-1], chars[n]
        # The same vowel sign never comes twice in a row.
        if a["c"] == b["c"] and re.match(f"[{joined.SIGN}]", a["c"]) and min(a["x1"]-a["x0"], b["x1"]-b["x0"]) < .01:
            del chars[n-1 if a["x1"]-a["x0"] < .01 else n]
            continue
        for size in range(min(n, len(chars)-n, 6), 0, -1):
            copy = chars[n:n+size]
            if ([c["c"] for c in copy] == [c["c"] for c in chars[n-size:n]] and copy[-1]["c"] not in joined.VIRAMA
                    and all(joined.JOINED.match(c["c"]) and c["x1"]-c["x0"] < .01 and abs(c["x"]-copy[0]["x"]) < .01 for c in copy)):
                del chars[n:n+size]
                break
        else:
            n += 1
    return chars


def apart(a, b, drawn):
    """Is there really an empty gap between two letters, or a shape that the file gives no letter?"""
    size, edge, widest = b["style"]["size"], a["x1"], 0
    for x, y, box, *_ in drawn:
        if abs(y-b["y"]) < size*.5 and box.x1 > edge and box.x0 < b["x0"]:
            widest, edge = max(widest, box.x0-edge), max(edge, box.x1)
    return max(widest, b["x0"]-edge) > size*.16


def widen(chars):
    """Text layers over scans give signs such as vowel marks no width, which looks like a space after them."""
    cell = next((c["x1"]-c["x0"] for c in chars if c["x1"]-c["x0"] > .1), 0)
    for n, c in enumerate(chars):
        if c["x1"]-c["x0"] > .1:
            cell = c["x1"]-c["x0"]
        elif joined.JOINED.match(c["c"]) and n+1 < len(chars):
            c["x1"] = min(c["x0"]+cell, max(c["x0"], chars[n+1]["x0"]))


def rows(page):
    """Lines that read left to right on screen, split at wide gaps such as table columns."""
    matrix, turn = page.rotation_matrix, page.rotation
    drawn = None
    upright = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}[turn]
    for number, block in enumerate(raw(page)):
        for line in block.get("lines", []):
            if any(abs(a-b) > .001 for a, b in zip(line["dir"], upright)):
                continue
            chars = []
            for part, span in enumerate(line["spans"]):
                style = {k: span[k] for k in ("font", "size", "flags", "color")}
                scan = span.get("alpha", 255) == 0
                for c in span["chars"]:
                    origin = pdf.Point(c["origin"])*matrix
                    box = (pdf.Rect(c["bbox"])*matrix).normalize()
                    chars.append(dict(c=c["c"].replace("\xa0", " "), x=origin.x, y=origin.y, x0=box.x0, x1=box.x1,
                                      y0=box.y0, y1=box.y1, style=style, scan=scan, raw=pdf.Rect(c["bbox"]), at=c["origin"], part=part))
            # Word leaves out the spaces between Hindi words. In a line that stores them, every gap is part of a word.
            spaced = SPACED.search("".join(c["c"] for c in chars))
            if any(joined.JOINED.match(c["c"]) for c in chars):
                if any(c["scan"] for c in chars):
                    widen(chars)
                else:
                    drawn = drawn or sorted(shapes(page), key=lambda s: s[0])
                    fill(once(chars), drawn)
            piece = []
            for c in chars:
                last = next((p for p in reversed(piece) if p["c"] != " "), None)
                if c["c"] != " " and last:
                    gap = c["x0"]-last["x1"]
                    if gap > max(c["style"]["size"], last["style"]["size"])*1.6 or c["scan"] != last["scan"]:
                        yield number, piece
                        piece = []
                    elif c["scan"] and piece[-1]["c"] != " " and (c["part"] != last["part"] or gap > c["style"]["size"]*.5):
                        # Read words come one to a part, and their letters are not always where the picture has them.
                        piece.append({**last, "c": " ", "x0": last["x1"], "x1": max(last["x1"], c["x0"]), "made": True})
                    elif not c["scan"] and gap > c["style"]["size"]*.16 and piece[-1]["c"] != " " and (not together(piece[-1], c) or not spaced and apart(last, c, drawn)):
                        piece.append({**last, "c": " ", "x0": last["x1"], "x1": c["x0"], "made": True})
                if c["c"] != " " or piece:
                    piece.append(c)
            if piece:
                yield number, piece


def tidy(chars):
    while chars and chars[-1]["c"] == " ":
        chars = chars[:-1]
    return chars


def make_line(chars):
    size = max(c["style"]["size"] for c in chars if c["c"] != " ")
    y = median(c["y"] for c in chars if c["c"] != " ")
    scan = chars[0]["scan"]
    top, bottom = (min(c["y0"] for c in chars), max(c["y1"] for c in chars)) if scan else (y-.8*size, y+.22*size)
    return dict(chars=chars, x0=min(c["x0"] for c in chars), x1=max(c["x1"] for c in chars), y=y, size=size, top=top, bottom=bottom)


def joins(above, below, lines, right):
    """Does the next line continue the same paragraph?"""
    size, pitch = above["size"], below["y"]-above["y"]
    if abs(below["size"]-size) > size*.08 or not size*.9 < pitch < size*1.9:
        return False
    if len(lines) > 1 and abs(pitch-(lines[1]["y"]-lines[0]["y"])) > size*.12:
        return False
    text = "".join(c["c"] for c in below["chars"])
    if BULLET.match(text) or right-lines[0]["x0"] < size*16:
        return False
    first = text.split(" ", 1)[0]
    room = below["chars"][min(len(first), len(below["chars"]))-1]["x1"]-below["x0"]+size*.25
    left, middle = min(x["x0"] for x in lines), abs((above["x0"]+above["x1"])-(below["x0"]+below["x1"]))/2
    # The line above must be full: the next word would not have fitted on it.
    if middle < size*.3 and abs(above["x0"]-below["x0"]) > size:
        return (above["x1"]-above["x0"])+room > (right-left)*.97
    return above["x1"]+room > right+.5 and below["x0"] < left+size*3 and below["x0"] > left-size*4


def build(lines, page):
    """Combine lines into one editable item."""
    chars, starts, hyphens = [], [], set()
    for n, line in enumerate(lines):
        if n:
            last, first = chars[-1]["c"], line["chars"][0]["c"]
            if last in "-\u00ad" and len(chars) > 1 and chars[-2]["c"].isalpha() and first.islower():
                chars.pop()
                hyphens.add(n)
            elif last != " ":
                chars.append({**chars[-1], "c": " ", "made": True})
        starts.append(len(chars))
        chars += line["chars"]
    left = min(x["x0"] for x in lines[1:] or lines)
    x0, x1 = min(x["x0"] for x in lines), max(x["x1"] for x in lines)
    size, align = lines[0]["size"], "left"
    if len(lines) > 1:
        near = lambda values: max(values)-min(values) < size*.25
        lefts, rights = [x["x0"] for x in lines[1:]], [x["x1"] for x in lines[:-1]]
        if near([x["x0"]+x["x1"] for x in lines]) and not near([x["x0"] for x in lines]):
            align, left = "center", x0
        elif near([x["x1"] for x in lines]) and not near([x["x0"] for x in lines]):
            align, left = "right", x0
        elif len(rights) > 1 and near(rights) and near(lefts):
            align = "justify"
    elif abs(x0+x1-page.rect.width) < 5 and x0 > page.rect.width*.15:
        align = "center"
    style = lines[0]["chars"][0]["style"]
    return dict(font=style["font"], size=size, origin=(lines[0]["x0"], lines[0]["y"]), lines=lines, chars=chars, text="".join(c["c"] for c in chars), starts=starts, hyphens=hyphens,
                display=pdf.Rect(x0, lines[0]["top"], x1, lines[-1]["bottom"]), angle=page.rotation, align=align,
                left=left, indent=lines[0]["x0"]-left if align in ("left", "justify") and len(lines) > 1 else 0,
                scan=chars[0]["scan"], pitch=median(b["y"]-a["y"] for a, b in zip(lines, lines[1:])) if len(lines) > 1 else 0)


def gathered(pieces):
    """Parts of one line with Hindi-type words, which a file can list in any order."""
    n = 0
    while n < len(pieces):
        a = pieces[n][1]
        for m, (_, b) in enumerate(pieces):
            if m == n or not a or not b or not a[0]["scan"] and not any(joined.JOINED.match(c["c"]) for c in (*a, *b)):
                continue
            size, gap = b[0]["style"]["size"], b[0]["x0"]-a[-1]["x1"]
            if abs(b[0]["y"]-a[-1]["y"]) < size*.12 and -size*.2 < gap < size*.7 and a[0]["scan"] == b[0]["scan"]:
                if gap > size*.12:
                    a.append({**a[-1], "c": " ", "x0": a[-1]["x1"], "x1": b[0]["x0"], "made": True})
                a.extend(b)
                del pieces[m]
                n = -1
                break
        n += 1
    return pieces


def items(page, whole=True):
    """Editable pieces of text on a page. whole=False keeps every line separate."""
    result, blocks, pieces = [], {}, []
    seen_lines = {}
    for number, chars in rows(page):
        # Some producers simulate bold by drawing a line twice a fraction of a
        # point apart. Keep one editable line, but account for both when erasing.
        key = "".join(c["c"] for c in chars)
        if key.strip() and not chars[0]["scan"] and not SHAPED.search(key):
            previous = seen_lines.get(key)
            if previous and all(a["scan"] == b["scan"] and a["style"] == b["style"]
                                and a.get("made") == b.get("made")
                                and max(abs(x-y) for x,y in zip(a["at"],b["at"])) <= .35
                                for a,b in zip(previous,chars)):
                for a,b in zip(previous, chars):
                    a.setdefault("overprints", []).append(b["at"])
                continue
            seen_lines[key] = chars
        chars = tidy(chars)
        if not chars:
            continue
        # Bold or changed words are often stored apart from the rest of their line.
        if pieces:
            last, first = pieces[-1][1][-1], chars[0]
            size, gap = first["style"]["size"], first["x0"]-last["x1"]
            if abs(first["y"]-last["y"]) < size*.12 and -size*.2 < gap < size*.7 and first["scan"] == last["scan"]:
                if gap > size*.12:
                    pieces[-1][1].append({**last, "c": " ", "x0": last["x1"], "x1": first["x0"], "made": True})
                pieces[-1][1].extend(chars)
                continue
        pieces.append((number, list(chars)))
    pieces = gathered(pieces)
    for number, chars in pieces:
        if chars and any(c["c"].strip() for c in chars):
            blocks.setdefault(number, []).append(make_line(chars))
    for lines in blocks.values():
        # The same baseline in one block means columns, which never flow into each other.
        columns = len({round(x["y"]) for x in lines}) < len(lines)
        right, group = max(x["x1"] for x in lines), []
        for line in lines:
            if group and whole and not columns and not line["chars"][0]["scan"] and joins(group[-1], line, group, right):
                group.append(line)
            else:
                if group:
                    result.append(build(group, page))
                group = [line]
        result.append(build(group, page))
    # Lines of one paragraph can be stored apart, for example after an earlier edit.
    n = 0
    while whole and n < len(result):
        a = result[n]
        above = a["lines"][-1]
        for b in result:
            below = b["lines"][0]
            if b is not a and not a["scan"] and not b["scan"] and abs(below["size"]-above["size"]) < .1 \
                    and joins(above, below, a["lines"], max(a["display"].x1, b["display"].x1)):
                result[n] = build(a["lines"]+b["lines"], page)
                at = next(k for k, o in enumerate(result) if o is b)
                del result[at]
                n = 0
                break
        else:
            n += 1
    for item in result:
        # A table cell in the middle of the page is not a centered title.
        if len(item["lines"]) == 1 and item["align"] == "center" and any(
                o is not item and o["display"].y0 < item["display"].y1-2 and o["display"].y1 > item["display"].y0+2 for o in result):
            item["align"] = "left"
    return result


# Fonts

class Face:
    """One way of drawing letters: a real font file, or a standard PDF font."""
    def __init__(self, code=None, font=None, exact=True):
        self.code, self.font, self.exact = code, font, exact

    def length(self, text, size):
        return self.font.text_length(text, size) if self.font else pdf.get_text_length(text, fontname=self.code, fontsize=size)


WINDOWS = {"Helvetica": "arial", "Times": "timesnewroman", "Courier": "couriernew"}


def family_of(style):
    name = style["font"].casefold()
    return "Courier" if style["flags"] & 8 or "cour" in name else "Times" if style["flags"] & 4 or "times" in name else "Helvetica"


def choose_face(doc, page, style, text, cache):
    letters = "".join(sorted(set(text)))
    key = style["font"], style.get("family"), style["bold"], style["italic"], letters
    if key in cache:
        return cache[key]
    family, face = style.get("family"), None
    if not family:
        name = style["font"]
        if style["restyled"]:
            name = fonts.variant(name, style["bold"], style["italic"])
        data = fonts.matching(doc, page, name, letters)
        if data:
            face = Face(font=pdf.Font(fontbuffer=data))
        known = fonts.plain(name) in fonts.STANDARD
        family = family_of(style)
    else:
        known = True
    if not face and letters.isascii():
        face = Face(FONTS[family][int(style["bold"])+2*int(style["italic"])], exact=known)
    if not face:
        ending = ("bold" if style["bold"] else "")+("italic" if style["italic"] else "")
        for name in (WINDOWS[family]+ending, WINDOWS[family], "arial"+ending, "segoeui", "segoeuisymbol"):
            path = fonts.installed().get(name)
            if path and fonts.covers(pdf.Font(fontfile=path), letters):
                face = Face(font=pdf.Font(fontfile=path), exact=known and name.startswith(WINDOWS[family]))
                break
    if not face:
        missing = next((c for c in letters if ord(c) > 126), letters[:1])
        raise ValueError(f"No installed font has the character “{missing}”.")
    cache[key] = face
    return face


def split(doc, page, style, letters, usual, cache):
    """The letters a style's own font can draw, and the ones that need another font."""
    def own(some):
        try:
            return choose_face(doc, page, style, some | {" "}, cache).exact
        except ValueError:
            return False
    if own(letters):
        return letters, set()
    good = letters & usual
    if not good or not own(good):
        return letters, set()       # The font can't be used at all, so one other font draws everything.
    good = good | {c for c in letters-good if own({c})}
    return (good, letters-good) if own(good) else (letters & usual, letters-usual)


# Layout

def restyle(s, change):
    if s.get("local"):
        change = {**change,**s["local"]}
    bold, italic = bool(s["flags"] & 16), bool(s["flags"] & 2)
    new = {**s, "bold": change.get("bold", bold), "italic": change.get("italic", italic), "size": s["size"]*change.get("scale", 1),
           "color": change.get("color", s["color"]), "family": change.get("family")}
    new["restyled"] = (new["bold"], new["italic"]) != (bold, italic)
    return new


def changes(meta, before):
    """What the user changed in the options bar, as rewrite() expects it."""
    change = {key: meta[key] for key in ("bold", "italic") if meta[key] != before[key]}
    if meta["size"] != before["size"]:
        change["scale"] = meta["size"]/before["size"]
    if any(abs(a-b) > .003 for a, b in zip(meta["color"], before["color"])):
        r, g, b = (round(c*255) for c in meta["color"])
        change["color"] = r << 16 | g << 8 | b
    if meta["family"] != "Original":
        change["family"] = meta["family"]
    return change


def styled(item, text, change):
    """Give each new character a style. Unchanged words keep theirs."""
    old = item["chars"]
    def style(c):
        return restyle(c["style"], change)
    known = {}
    styles = [known.setdefault(id(c["style"]), None) or known.update({id(c["style"]): style(c)}) or known[id(c["style"])] for c in old]
    result = []
    for tag, a, b, c, d in SequenceMatcher(None, item["text"], text, autojunk=False).get_opcodes():
        for n in range(c, d):
            source = a+n-c if tag == "equal" else min(a+n-c, b-1) if tag == "replace" else max(0, a-1)
            result.append((text[n], styles[min(source, len(styles)-1)]))
    for start,length,local in change.get("rich",()):
        variants = {}
        for i in range(start,min(start+length,len(result))):
            letter, base = result[i]
            if id(base) not in variants:
                style = {**base,**local}
                style["restyled"] = (style["bold"],style["italic"]) != (bool(style["flags"]&16),bool(style["flags"]&2))
                variants[id(base)] = style
            result[i] = letter,variants[id(base)]
    return result


def arrange(chars, measure, first, width):
    """Break styled characters into lines. Returns [(parts, natural width, forced end)]."""
    lines, line, used, gap = [], [], 0, []
    word = []

    def runs(letters):
        out = []
        for char, style in letters:
            if out and out[-1][1] is style:
                out[-1][0] += char
            else:
                out.append([char, style])
        return out

    def size(letters):
        return sum(measure(text, style) for text, style in runs(letters))

    def flush():
        nonlocal line, used, gap, word
        if not word:
            return
        space, need = size(gap) if line else 0, size(word)
        room = width-(first if not lines else 0)
        if line and used+space+need > room:
            lines.append((line, used, False))
            line, used, space = [], 0, 0
            room = width
        while need > room and not line and len(word) > 1:
            # A word wider than the whole line continues on the next one.
            fit, part = 1, size(word[:1])
            while fit < len(word)-1 and part+size(word[fit:fit+1]) <= room:
                part += size(word[fit:fit+1])
                fit += 1
            part = size(word[:fit])
            lines.append(([(0, runs(word[:fit]), part)], part, True))
            word, room = word[fit:], width
            need = size(word)
        line.append((space, runs(word), need))
        used += space+need
        gap, word = [], []

    for char, style in chars:
        if char == "\n":
            flush()
            lines.append((line, used, True))
            line, used, gap = [], 0, []
        elif char == " ":
            flush()
            gap.append((char, style))
        else:
            word.append((char, style))
    flush()
    lines.append((line, used, True))
    return lines


def line_width(item):
    """The width of a paragraph, chosen so that its present line breaks stay where they are."""
    lines, size = item["lines"], item["lines"][0]["size"]
    most = item["display"].x1-item["left"]
    normal = most+size*.06
    if len(lines) < 2 or item["align"] == "justify":
        return normal
    used, next_fit = [], []
    for n, line in enumerate(lines):
        used.append(line["x1"]-line["x0"]+(item["indent"] if n == 0 else 0))
        if n:
            word = "".join(c["c"] for c in line["chars"]).split(" ", 1)[0]
            wide = line["chars"][len(word)-1]["x1"]-line["x0"] if word else 0
            next_fit.append(used[n-1]+wide+(0 if n in item["hyphens"] else size*.2))
    return (max(used)+min(next_fit))/2 if max(used) < min(next_fit) < normal else normal


def limits(page, item, others):
    """How far text may grow to the right and downward before it meets something else."""
    box, area = item["display"], page.rect
    right, bottom = area.width-max(14, min(box.x0, 40)), area.height-14
    if box.x1 > right:
        right = area.width-6
    turn = page.rotation_matrix
    same = lambda r: max(abs(a-b) for a, b in zip(r, box)) < .5
    solid = [o["display"] for o in others if not same(o["display"])]
    for image in page.get_image_info():
        solid.append((pdf.Rect(image["bbox"])*turn).normalize())
    for shape in page.get_drawings():
        for part in shape["items"]:
            if part[0] == "re":
                solid.append((pdf.Rect(part[1])*turn).normalize())
            elif part[0] == "l":
                solid.append(pdf.Rect(part[1]*turn, part[2]*turn).normalize())
            elif part[0] == "qu":
                solid.append((part[1].rect*turn).normalize())
    middle = pdf.Point((box.x0+box.x1)/2, (box.y0+box.y1)/2)
    for r in solid:
        if r.x0 <= box.x0+1 and r.x1 >= box.x1-1 and r.y0 <= middle.y <= r.y1 and r.height > 2:
            # A colored box or table cell around the text.
            right, bottom = min(right, max(r.x1-3, box.x1)), min(bottom, max(r.y1-1, box.y1))
        elif r.x0 >= box.x1-1 and r.y0 < box.y1-1 and r.y1 > box.y0+1:
            right = min(right, r.x0-4)
        if r.y0 >= box.y1-2 and r.x0 < box.x1 and r.x1 > box.x0:
            bottom = min(bottom, r.y0-1)
    return max(right, box.x1), max(bottom, box.y1)


# Changing the page

def glyphs(page, extra=0):
    return Counter((c["c"], round(c["origin"][0]), round(c["origin"][1])) for block in raw(page, extra) for line in block.get("lines", [])
                   for span in line["spans"] for c in span["chars"] if c["c"].strip("\xa0 "))


def remove(page, chars):
    """Delete exactly these characters. Anything else going missing cancels the change."""
    if any(page.annots(types=[pdf.PDF_ANNOT_REDACT])):
        raise ValueError("Resolve pending redactions before editing existing text.")
    inside = {id(b) for a, b in zip(chars, chars[1:]) if together(a, b)}
    chars = [c for c in chars if not c.get("made") and c["c"].strip()]
    # Joined words are checked by their drawn shapes, because the letters beside them move when one goes.
    shaped = any(joined.JOINED.match(c["c"]) for c in chars)
    before = glyphs(page, DRAWN if shaped else 0)
    across = page.rotation in (90, 270)
    words, last = [], None
    for c in chars:
        r = c["raw"]
        size = c["style"]["size"]
        # A thin strip through the letters avoids the lines above and below.
        if across:
            sign = 1 if page.rotation == 270 else -1
            middle = c["at"][0]+sign*.27*size
            strip = pdf.Rect(middle-.06*size, r.y0+min(.1, r.height*.2), middle+.06*size, r.y1-min(.1, r.height*.2))
        else:
            sign = 1 if page.rotation == 180 else -1
            middle = (r.y0+r.y1)/2 if c["scan"] else c["at"][1]+sign*.27*size
            strip = pdf.Rect(r.x0+min(.1, r.width*.2), middle-.06*size, r.x1-min(.1, r.width*.2), middle+.06*size)
        if last and (abs(words[-1].x0-strip.x0) < .3 and abs(words[-1].x1-strip.x1) < .3 if across else abs(words[-1].y0-strip.y0) < .3) \
                and (min(abs(words[-1].y1-strip.y0), abs(words[-1].y0-strip.y1)) if across else abs(strip.x0-words[-1].x1)) < size*(1.7 if id(c) in inside else .35):
            words[-1] |= strip
        else:
            words.append(strip)
        last = c
    for strip in words:
        page.add_redact_annot(strip, fill=False, cross_out=False)
    redaction.apply(page, images=0, graphics=0)
    after = glyphs(page, DRAWN if shaped else 0)
    gone = before-after
    if shaped:
        size = max(c["style"]["size"] for c in chars)
        reach = [(w+(-1.5, -size*.5, 1.5, size*.8)) if not across else (w+(-size*.8, -1.5, size*.8, 1.5)) for w in words]
        wanted = Counter({key: n for key, n in before.items() if any(r.x0 <= key[1] <= r.x1 and r.y0 <= key[2] <= r.y1 for r in reach)})
    else:
        wanted = Counter((c["c"], round(x), round(y)) for c in chars
                         for x,y in (c["at"], *c.get("overprints", ())))
    if after-before or gone != wanted:
        raise Unsafe("This text overlaps other content or uses a complex layout. "
                     "The change was cancelled to protect the surrounding text.")


def draw(page, parts):
    """Write pieces of text: [(x, y, text, face, size, color)] in displayed points."""
    turn, back = page.rotation, page.derotation_matrix
    if turn:
        page.set_rotation(0)
    try:
        for x, y, text, face, size, color in parts:
            point = pdf.Point(x, y)*back
            ink = [(color >> shift & 255)/255 for shift in (16, 8, 0)]
            if face.font:
                writer = pdf.TextWriter(page.rect)
                # The writer ignores uneven cropping at the top and bottom.
                crop, media = page.cropbox, page.mediabox
                point.y += crop.y0-(media.height-crop.y1)
                writer.append(point, text, font=face.font, fontsize=size)
                writer.write_text(page, color=ink, morph=(point, pdf.Matrix(turn)) if turn else None)
            else:
                page.insert_text(point, text, fontname=face.code, fontsize=size, color=ink, rotate=turn)
    finally:
        if turn:
            page.set_rotation(turn)


def rewrite(doc, page, item, text, change=None, others=None, cache=None):
    """Replace an item's text and flow it again. Returns True when every font was matched."""
    if item["scan"]:
        return rewrite_scan(page, item, text)
    change, cache = change or {}, {} if cache is None else cache
    text = text.expandtabs(4).rstrip()
    if not text.strip():
        remove(page, item["chars"])
        return True
    if unreadable(item):
        raise ValueError(UNREADABLE)
    if SHAPED.search(text):
        return rewrite_shaped(doc, page, item, text, change, others, cache)
    lines, start, first = item["lines"], 0, 0
    if not change:
        if text == item["text"]:
            return True
        same = next((i for i, (a, b) in enumerate(zip(item["text"], text)) if a != b), min(len(text), len(item["text"])))
        # Lines before the first change stay exactly as they are.
        first = max(n for n, at in enumerate(item["starts"]) if at <= same)
        while first and first in item["hyphens"]:
            first -= 1
        start = item["starts"][first]
    chars = styled(item, text, change)[start:]
    wanted = {}
    for char, style in chars:
        if char not in " \n":
            wanted.setdefault(id(style), [style, set()])[1].add(char)
    faces, twins, usual = {}, {}, set(item["text"])
    for key, (style, letters) in wanted.items():
        good, lost = split(doc, page, style, letters, usual, cache)
        faces[key] = choose_face(doc, page, style, good | {" "}, cache)
        if lost:
            # Only the letters that the font lacks come from another font.
            twins[key] = twin, _ = dict(style), lost
            face = choose_face(doc, page, style, lost, cache)
            faces[id(twin)] = Face(face.code, face.font, exact=False)
    if twins:
        chars = [(c, twins[id(s)][0] if id(s) in twins and c in twins[id(s)][1] else s) for c, s in chars]
    spare = next(iter(faces.values()))
    measure = lambda s, style: faces.get(id(style), spare).length(s, style["size"])
    others = items(page) if others is None else others
    right, bottom = limits(page, item, others)
    several = len(lines) > 1
    scale = change.get("scale", 1)
    left, box = item["left"], item["display"]
    width = line_width(item) if several else right-left+lines[0]["size"]*.06
    if item["align"] == "center" and not several:
        half = (box.x0+box.x1)/2
        width = 2*min(half-14, right-half)
    indent = item["indent"] if first == 0 else 0
    flow = arrange(chars, measure, indent, width)
    if not several and item["align"] == "left" and len(flow) > 1 and box.width < lines[0]["size"]*12 and "\n" not in text and right-box.x1 < lines[0]["size"]*2:
        raise NoRoom("There isn’t enough space for this text. Shorten it or choose a smaller size.")
    pitch = (item["pitch"] or lines[0]["size"]*1.25)*scale
    y = lines[first]["y"]+(lines[0]["size"]*(scale-1)*.8 if first == 0 else 0)
    last = y+pitch*(len(flow)-1)+lines[0]["size"]*scale*.22
    if last > max(bottom, lines[-1]["bottom"])+.6:
        raise NoRoom("There isn’t enough space below for the extra lines. Shorten the text or choose a smaller size.")
    parts,underlines = [],[]
    for n, (words, used, ended) in enumerate(flow):
        x = left+(indent if n == 0 else 0)
        stretch = 0
        if item["align"] == "center":
            x = (box.x0+box.x1)/2-used/2
        elif item["align"] == "right":
            x = box.x1-used
        elif item["align"] == "justify" and not ended and len(words) > 1:
            stretch = max(0, box.x1-x-used)/(len(words)-1)
        run = None
        for i, (space, pieces, _) in enumerate(words):
            x += space+(stretch if i else 0)
            for s, style in pieces:
                face = faces[id(style)]
                # Join words of one style, so the text stays easy to select and search.
                if run and not stretch and run[3] is face and run[4:] == [style["size"], style["color"]]:
                    run[2] += " "*(1 if space and s is pieces[0][0] else 0)+s
                else:
                    run = [x, y+pitch*n, s, face, style["size"], style["color"]]
                    parts.append(run)
                next_x = x+face.length(s, style["size"])
                if style.get("underline"):
                    underlines.append((x,next_x,y+pitch*n+style["size"]*.13,style["color"],style["size"]))
                x = next_x
    remove(page, [c for line in lines[first:] for c in line["chars"]])
    draw(page, parts)
    for x0,x1,baseline,color,size in underlines:
        ink = [(color >> shift & 255)/255 for shift in (16,8,0)]
        page.draw_line(pdf.Point(x0,baseline)*page.derotation_matrix,pdf.Point(x1,baseline)*page.derotation_matrix,
                       color=ink,width=max(.5,size*.055))
    return all(face.exact for face in faces.values())


UNREADABLE = ("This file stores some of these letters wrongly, so changing the words here would spoil them. "
              "Use White out and then Add text instead.")


def unreadable(item):
    """True when joined Hindi-type letters come out of the file as unrelated signs."""
    return bool(SHAPED.search(item["text"]) and STRAY.search(item["text"]))


def latin_face(doc, page, style, text, usual, cache):
    """The style's own font for the plain letters in a text with Hindi or similar words, or None."""
    shaped = set(SHAPED.findall(text))
    plain = {c for c in text if c not in shaped and c != "\n"}
    if not any(c.isalnum() for c in plain):
        return None, plain
    try:
        good, _ = split(doc, page, style, plain, usual, cache)
        face = choose_face(doc, page, style, good | {" "}, cache)
    except ValueError:
        return None, plain
    # A font with single Hindi letters, but no rules to join them, would spoil the words.
    return (None, plain) if face.font and any(face.font.has_glyph(ord(c)) for c in shaped) else (face, good)


def rewrite_shaped(doc, page, item, text, change, others, cache):
    """Hindi and similar scripts need joined letters, which the HTML renderer supplies."""
    style = styled(item, "x", change)[0][1]
    right, bottom = limits(page, item, items(page) if others is None else others)
    box = item["display"]
    size = style["size"]
    area = pdf.Rect(box.x0, item["lines"][0]["y"]-size*1.05, (box.x1 if len(item["lines"]) > 1 else right)+1, max(bottom, box.y1)+size*.3)
    align, several = item["align"], len(item["lines"]) > 1
    if align == "center" and not several:
        half = (box.x0+box.x1)/2
        reach = min(half-14, right-half)
        area.x0, area.x1 = half-reach, half+reach
    elif align == "right":
        area.x0, area.x1 = min(14, box.x0), box.x1
    pitch = item["pitch"]/item["lines"][0]["size"] if several and item["pitch"] else 1.25
    kind = {"Helvetica": "sans-serif", "Times": "serif", "Courier": "monospace"}[style["family"] or family_of(style)]
    face, good = latin_face(doc, page, style, text, set(item["text"]), cache)
    archive, own = None, ""
    if face:
        # The font keeps its name, so the next change finds it again.
        name = {"Helvetica": "Helvetica", "Times": "Times-Roman", "Courier": "Courier"}[style["family"]] if style["family"] else style["font"].split("+")[-1]
        # Only the needed letters go in, so spaces stay normal spaces that a search can find.
        font = face.font or pdf.Font(face.code)
        archive = pdf.Archive(screenfont.rebuild(font, name, {ord(c): font.has_glyph(ord(c)) for c in good | {" "}}), "own.ttf")
        own, kind = "@font-face{font-family:own;src:url(own.ttf)}", "own,"+kind
    bold, italic = style["bold"] and not face, style["italic"] and not face
    css = (f"{own}body{{margin:0;font-family:{kind};font-size:{size}px;line-height:{pitch:.3f};text-align:{align};color:#{style['color']:06x};"
           f"font-weight:{'bold' if bold else 'normal'};font-style:{'italic' if italic else 'normal'}}}")
    html = "<br>".join(map(escape, text.split("\n")))
    with pdf.open() as trial:
        # See where the first line lands, then put it exactly where the old one was.
        sheet = trial.new_page(width=page.rect.width, height=page.rect.height)
        sheet.insert_htmlbox(area, html, css=css, archive=archive, scale_low=1)
        first = next((s["origin"][1] for b in sheet.get_text("dict")["blocks"] for line in b.get("lines", []) for s in line["spans"]), None)
        if first:
            area.y0 += item["lines"][0]["y"]-first
    remove(page, item["chars"])
    spare, _ = joined.insert(page, area*page.derotation_matrix, html, text, css=css, archive=archive, rotate=page.rotation, scale_low=1)
    if spare < 0:
        raise NoRoom("There isn’t enough space for this text. Shorten it or choose a smaller size.")
    return False


def move(doc, page, item, dx, dy):
    """Move an item without changing its line breaks."""
    if item["scan"]:
        raise ValueError("Words in a scan are part of the picture, so they can be changed but not moved.")
    if SHAPED.search(item["text"]):
        raise ValueError("Text in this script can be changed but not moved.")
    box = item["display"]+(dx, dy, dx, dy)
    if box.x1 < 5 or box.y1 < 5 or box.x0 > page.rect.width-5 or box.y0 > page.rect.height-5:
        raise ValueError("The new position is outside the page.")
    styles, runs, cache = {}, [], {}
    for line in item["lines"]:
        run = None
        for c in line["chars"]:
            s = c["style"]
            style = styles.setdefault(id(s), {**s, "bold": bool(s["flags"] & 16), "italic": bool(s["flags"] & 2), "restyled": False})
            if c["c"] == " " or run is None or run[3] is not style:
                run = None if c["c"] == " " else [c["x"]+dx, c["y"]+dy, c["c"], style]
                if run:
                    runs.append(run)
            else:
                run[2] += c["c"]
    letters = {}
    for run in runs:
        letters.setdefault(id(run[3]), set()).update(run[2])
    parts = [(x, y, s, choose_face(doc, page, style, letters[id(style)], cache), style["size"], style["color"]) for x, y, s, style in runs]
    remove(page, item["chars"])
    draw(page, parts)
    return all(part[3].exact for part in parts)


# Words that are part of a scanned picture

def scan_words(item):
    words, word = [], []
    for c in item["chars"]+[{"c": " "}]:
        if c["c"] == " ":
            if word:
                words.append(word)
            word = []
        else:
            word.append(c)
    return [("".join(c["c"] for c in w), pdf.Rect(w[0]["x0"], min(c["y0"] for c in w), w[-1]["x1"], max(c["y1"] for c in w)), w) for w in words]


def scan_look(page, item):
    """How the words of a scanned line are printed. Also corrects the line's place and size, which the text layer only estimates."""
    if "look" not in item:
        words = scan_words(item)
        found = item["look"] = lettering.look(page, words)
        # One style for each word and for the gap after it.
        gaps = [b["x"]-a["x"]-a["wide"] for a, b in zip(found["words"], found["words"][1:])]
        usual = median(gaps) if gaps else found["size"]*.25
        styles = []
        for word, gap, (text, _, _) in zip(found["words"], gaps+[usual], words):
            red, green, blue = word["ink"]
            style = dict(print=text, font=word["font"], name=word["name"], bold=word["bold"], size=word["size"], color=red << 16 | green << 8 | blue, wide=word["wide"], extra=word["extra"], gap=gap)
            styles += [style, {**style, "print": " ", "wide": gap}]
        found["styles"] = styles
        line = item["lines"][0]
        line.update(y=found["y"], size=found["size"], top=found["top"], bottom=found["bottom"])
        item.update(size=found["size"], left=found["words"][0]["x"], align="left",
                    display=pdf.Rect(words[0][1].x0, found["top"], words[-1][1].x1, found["bottom"]))
    return item["look"]


def unsure(look):
    """Numbers of the words that don't look like the picture: most often a letter or sign was missed in reading.
    Letters that look alike, such as o and a, can't be told apart this way."""
    errors = [word.get("error", 0) for word in look["words"]]
    if not errors:
        return set()
    usual = median(errors)
    return {n for n, (error, style) in enumerate(zip(errors, look["styles"][::2]))
            if error > max(.4, usual*2.2) and sum(c.isalnum() for c in style["print"]) >= 2}


def scan_changed(item, text):
    """(number of the first changed word, where the changed text starts). The number is None while nothing changed."""
    old, new = [(m[0], m.start()) for m in re.finditer(r"\S+", item["text"])], [(m[0], m.start()) for m in re.finditer(r"\S+", text)]
    same = 0
    while same < min(len(old), len(new)) and old[same] == new[same]:
        same += 1
    if same == len(old) == len(new):
        return None, len(text)
    return same, new[same][1] if same < len(new) else len(text)


def scan_cover(page, item, first, end=None):
    """The part of the picture that is painted over when words change."""
    words, found = scan_words(item), item["look"]
    end = len(words) if end is None else end
    if first >= end:
        return None
    x0 = max(words[first][1].x0-1.2, words[first-1][1].x1+.3 if first else 0)
    x1 = min(words[end-1][1].x1+1.2, words[end][1].x0-.5 if end < len(words) else page.rect.width)
    # OCR can stop just inside the last stroke. Limit extra clearance to
    # the line end, keeping the space before the next word untouched.
    if end == len(words):
        last = found["words"][-1]
        x1 = min(page.rect.width, x1+1, max(x1, last["x"]+last["wide"]+1))
    return pdf.Rect(x0, found["top"]-.02*found["size"], x1, found["bottom"]+.055*found["size"])


def remove_ocr_word(page, chars):
    """Remove an isolated invisible OCR word, even under overlapping text boxes."""
    # Both glyphs and character origins use unrotated page coordinates.
    if not chars or any(page.annots(types=[pdf.PDF_ANNOT_REDACT])):
        return False
    text = "".join(c["c"] for c in chars)
    if (len(text) < 2 and text != "-") or not all(c["scan"] for c in chars):
        return False
    doc = page.parent
    needle = re.compile(b"<" + text.encode("utf-16-be").hex().encode() + rb">\s*Tj\b", re.I)
    grouped = {}
    for xref in dict.fromkeys(x[0] for x in page.get_xobjects()):
        data = doc.xref_stream(xref) or b""
        if b"3 Tr" in data and re.findall(rb"(\d+)\s+Tr\b", data) == [b"3"] and needle.search(data):
            grouped.setdefault(data, []).append(xref)
    # Our saved scan patches have a separate, one-word search layer with
    # a trailing space. Only accept streams produced by hide_words.
    own = re.compile(rb"q\s+[-.0-9 ]+\s+cm\s+BT 3 Tr /MHScanText 1 Tf [-.0-9 ]+ Tm <"
                     + text.encode("utf-16-be").hex().encode() + rb"0020> Tj ET\s+Q", re.I)
    for xref in dict.fromkeys(page.get_contents()):
        data = doc.xref_stream(xref) or b""
        if own.fullmatch(data):
            grouped.setdefault(data, []).append(xref)
    if not grouped:
        return False
    shared = set()
    for other in doc:
        if other.number != page.number:
            shared.update(other.get_contents())
            shared.update(x[0] for x in other.get_xobjects())
    before = glyphs(page)
    target = Counter((c["c"], round(c["at"][0]), round(c["at"][1])) for c in chars)
    if target - before:
        return False
    # All duplicates at this exact place must disappear. Every other glyph must stay.
    remaining = Counter({k: v for k,v in before.items() if k not in target})
    for data, refs in grouped.items():
        if shared.intersection(refs):
            continue
        saved_word = own.fullmatch(data)
        matches = [saved_word] if saved_word else list(needle.finditer(data))
        if len(matches) > 24:
            continue
        for match in matches:
            trial = b"q Q" if match.re is own else data[:match.start()] + b"<>Tj" + data[match.end():]
            for xref in refs:
                doc.update_stream(xref, trial)
            if glyphs(page) == remaining:
                return True
            for xref in refs:
                doc.update_stream(xref, data)
    return False


def scan_neighbors(page, first):
    """Offer consecutive left-aligned or centered scan lines, once per baseline."""
    def box(item):
        words = scan_words(item)
        return words[0][1] | words[-1][1]

    result = [first]
    anchor = box(first)
    base = (anchor.y0+anchor.y1)/2
    size = first["size"]
    candidates = []
    for item in items(page, False):
        if not item["scan"] or not item["text"].strip():
            continue
        r = box(item)
        offset = min(abs(r.x0-anchor.x0), abs(r.x0+r.x1-anchor.x0-anchor.x1)/2)
        if offset <= size*1.6 and r.height < size*4 and r.width > size*1.5:
            candidates.append(((r.y0+r.y1)/2, offset, item))
    for middle, _, item in sorted(candidates, key=lambda entry: entry[:2]):
        if middle-base < size*.55:
            continue
        if middle-base > size*3.1 or len(result) >= 24:
            break
        result.append(item)
        base = middle
    return result


def scan_style(styles, index, word):
    """When replacing mixed scripts, take weight and ink from the same script."""
    style = styles[index]
    shaped = bool(SHAPED.search(word))
    if shaped == bool(SHAPED.search(style["print"])) and any(c.isalpha() for c in style["print"]):
        return style
    matches = [s for s in styles if bool(SHAPED.search(s["print"])) == shaped
               and any(c.isalpha() for c in s["print"])]
    if not matches:
        return style
    peer = max(matches, key=lambda s: len(s["print"]))
    return {**style, **{key: peer[key] for key in ("name","bold","color","size")}}


def scan_face(word, style):
    name, bold = style["name"], "bold"*style["bold"]
    if bool(SHAPED.search(word)) != (lettering.plain(name) in lettering.JOINED):
        # Hindi typed in an English line, or the other way round.
        name = ("nirmala" if SHAPED.search(word) else lettering.JOINED[lettering.plain(name)][1])+bold
    if not lettering.exists(name) or not lettering.covers(name, word):
        name = ("nirmala" if SHAPED.search(word) else "arial")+bold
        if not lettering.exists(name) or not lettering.covers(name, word):
            raise ValueError("No installed font has all of these characters.")
    return name


def scan_gap(look, style, word):
    size = style["size"]
    # A fitted outline already includes the font's letter advances.
    # On tinted scans a noisy fit can otherwise consume an entire space
    # after reopening. Keep deliberately wide column gaps intact.
    gap = style["extra"]*len(word)+style["gap"]
    if min(look["paper"]) <= 244 and style["gap"] < size*.75:
        gap = max(.32*size, min(.46*size, style["gap"]))
    return gap


def scan_layout(page, rows, text, wrap):
    """Keep explicit breaks or wrap into the original column without adding rows."""
    if not text.strip():
        raise NoRoom("Enter some text for the selected lines.")
    if not wrap:
        result = text.split("\n")
        if len(result) != len(rows):
            raise NoRoom("Keep one line per selected row or choose Wrap paragraph.")
        return result

    looks = [scan_look(page, row) for row in rows]
    column = max(scan_words(row)[-1][1].x1 for row in rows)
    centered = all(abs(row["display"].x0+row["display"].x1-page.rect.width)<6 for row in rows)
    words = text.split()
    result, n = [], 0
    for row, look in zip(rows, looks):
        right = row["display"].x1 if centered else column
        start = n
        x = look["words"][0]["x"]
        styles = look["styles"][::2]
        while n < len(words):
            style = scan_style(styles, min(n-start, len(styles)-1), words[n])
            word, size = words[n], style["size"]
            name = scan_face(word, style)
            end = x+lettering.measure(name, word)[0]*size
            if end > right+1:
                break
            x = end+scan_gap(look, style, word)
            n += 1
        if n == start and n < len(words):
            raise NoRoom("A word is too wide for this paragraph.")
        result.append(" ".join(words[start:n]))
    if n < len(words):
        raise NoRoom("The paragraph needs more lines. Shorten it or select more lines.")
    return result


def fit_scan_row(parts, top, bottom):
    """Reserve vertical room for vowel signs, ascenders and descenders."""
    if not parts or not any(SHAPED.search(part[2]) for part in parts):
        return parts
    limits = []
    for x,y,word,name,size,color in parts:
        box = lettering.outline(name, word)[0].boundingRect()
        limits.append((box.top()*size/lettering.UNIT, box.bottom()*size/lettering.UNIT))
    high, low = min(a for a,b in limits), max(b for a,b in limits)
    factor = min(1, (bottom-top)/max(.01,low-high))
    if factor < .8:
        raise NoRoom("The vowel marks need more space between these lines.")
    baseline = min(bottom-low*factor, max(top-high*factor, parts[0][1]))
    origin = parts[0][0]
    return [(origin+(x-origin)*factor, baseline, word, name, size*factor, color)
            for x,y,word,name,size,color in parts]


def rewrite_rows(page, rows, lines):
    """Called inside one document change so failures roll back the entire edit."""
    looks = [scan_look(page, row) for row in rows]
    for upper, lower in zip(looks, looks[1:]):
        if lower["y"]-upper["y"] < .78*min(upper["size"],lower["size"]):
            raise Unsafe("These lines are too close. Edit one line at a time.")
    # Pool noisy ink estimates only for matching faces at similar sizes.
    # Distinct headings and emphasis keep their own stroke weight.
    samples = [(word["name"], word["size"], word["ink_weight"])
               for look in looks for word in look["words"] if "ink_weight" in word]
    for idx,(row,line,look) in enumerate(zip(rows, lines, looks, strict=True)):
        if SHAPED.search(line):
            top = looks[idx-1]["y"]+.20*(look["y"]-looks[idx-1]["y"]) if idx else max(0, look["y"]-look["size"]*1.05)
            bottom = look["y"]+.12*(looks[idx+1]["y"]-look["y"]) if idx+1 < len(looks) else min(page.rect.height, look["y"]+look["size"]*.4)
            row = dict(row, vertical_room=(top,bottom))
        words = look["words"]
        peers = [value for name,size,value in samples
                 if name == words[0]["name"] and abs(size-look["size"]) < .06*size]
        if peers and all(w["name"] == words[0]["name"] for w in words):
            row = dict(row, paragraph_weight=median(peers))
        bounds = row["display"]
        centered = abs(bounds.x0+bounds.x1-page.rect.width) < 6
        rewrite_scan(page, row, line, center=centered)


def rewrite_scan(page, item, text, center=False):
    """Cover the changed words with the paper color and print the new ones like the old."""
    words, new = scan_words(item), text.split()
    if [w[0] for w in words] == new:
        return True
    look = scan_look(page, item)
    styles, count = look["styles"][::2], len(words)
    a = 0
    while a < min(count, len(new)) and words[a][0] == new[a]:
        a += 1
    b = 0
    while b < min(count, len(new))-a and words[-1-b][0] == new[-1-b]:
        b += 1
    # Each new word looks like the old word it was typed into.
    marks = item.get("marks") or []
    if len(marks) != len(new):
        marks = [n if n < a else count-(len(new)-n) if n >= len(new)-b else max(0, min(n, count-b-1)) for n in range(len(new))]
    x = look["words"][a]["x"] if a < count else look["words"][-1]["x"]+look["words"][-1]["wide"]+styles[-1]["gap"]
    parts, end = [], count
    for n in range(a, len(new)):
        style, word = scan_style(styles, marks[n], new[n]), new[n]
        size = style["size"]
        if n == len(new)-b and abs(x-look["words"][count-b]["x"]) < size*.12:
            end = count-b        # The words after the change can stay as they are.
            break
        name = scan_face(word, style)
        parts.append((x, look["y"], word, name, size, style["color"]))
        x += lettering.measure(name, word)[0]*size
        if x > page.rect.width-6:
            raise NoRoom("There isn’t enough space on this line. Use fewer or shorter words.")
        x += scan_gap(look, style, word)
    old = [c for w in words for c in w[2]]
    line = median(c["y"] for c in old), median(c["y1"]-c["y0"] for c in old)
    if a < end:
        cover = scan_cover(page, item, a, end)
        if "vertical_room" in item:
            parts = fit_scan_row(parts, *item["vertical_room"])
        if center and parts and a == 0 and end == count:
            px, _, word, font, size, _ = parts[-1]
            width = px+lettering.measure(font, word)[0]*size-parts[0][0]
            if width < cover.width:
                shift = (cover.x0+cover.x1-width)/2-parts[0][0]
                parts = [(x+shift, *rest) for x,*rest in parts]
        # A longer line may use empty paper but must not paint over the
        # next table cell, another word or a vertical rule.
        if parts:
            right = max(px+lettering.measure(font, word)[0]*size
                        for px, _, word, font, size, _ in parts)
            if right > cover.x1 + .75:
                extra = pdf.Rect(cover.x1+.5, cover.y0, right, cover.y1)
                strip = page.get_pixmap(clip=extra, matrix=pdf.Matrix(2,2),
                                        colorspace=pdf.csGRAY, annots=False)
                threshold = sum(look["paper"])/3-55
                if sum(v < threshold for v in strip.samples) >= 4:
                    raise NoRoom("The longer text would cover nearby content. Try a shorter line.")
        weight = median(w.get("ink_weight", 0) for w in look["words"][a:end])
        if "paragraph_weight" in item:
            weight = (weight+item["paragraph_weight"])/2
        patch = lettering.scan_patch(page, cover, look["paper"], parts, weight)
        # Each scan word can belong to several coincident OCR layers.
        # Verify them one at a time, keeping normal removal for other formats.
        pending = []
        for _, _, chars in words[a:end]:
            if not remove_ocr_word(page, chars):
                pending.extend(chars)
        if pending:
            remove(page, pending)
        if patch:
            image, widths, frame = patch
            page.insert_image(frame*page.derotation_matrix, pixmap=image, rotate=page.rotation, keep_proportion=False)
            for part, width in zip(parts, widths):
                lettering.hide_words(page, [(part[0], line[0], part[2], width, line[1])])
            return True
        page.draw_rect(cover*page.derotation_matrix, color=None, fill=[v/255 for v in look["paper"]], width=0)
    lettering.print_words(page, parts, line)
    return True


# Find and replace

def pattern(query, case=False, words=False):
    body = r"\s+".join(map(re.escape, query.split()))
    if words:
        body = (r"(?<!\w)" if re.match(r"\w", query.strip()) else "")+body+(r"(?!\w)" if re.search(r"\w$", query.strip()) else "")
    return re.compile(body, 0 if case else re.I)


def replace_page(doc, number, find, new, skip=frozenset(), only=None, cache=None, selected=None):
    """Replace matches on one page. only is a displayed box: change just the match starting there.

    Returns (replaced, [(item number, reason)]). Raises Unsafe with .item set when the page can't be trusted.
    """
    page = doc[number]
    found, done, failed = items(page), 0, []
    for n, item in enumerate(found):
        matches = list(find.finditer(item["text"]))
        if selected is not None:
            starts = selected.get((n,item["text"]),())
            matches = [m for m in matches if m.start() in starts]
        if only is not None:
            matches = [m for m in matches if pdf.Rect(*(item["chars"][m.start()][k] for k in ("x0", "y0", "x1", "y1"))).intersects(only)][:1]
        if not matches:
            continue
        if (number, n) in skip:
            failed.append((n, "overlaps other content"))
            continue
        text, at = "", 0
        for m in matches:
            text += item["text"][at:m.start()]+new
            at = m.end()
        text += item["text"][at:]
        try:
            rewrite(doc, page, item, text, others=found, cache=cache)
            done += len(matches)
        except Unsafe as exc:
            exc.item = number, n
            raise
        except ValueError as exc:
            failed.append((n, str(exc)))
    return done, failed
