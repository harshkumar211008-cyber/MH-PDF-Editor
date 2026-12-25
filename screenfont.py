"""Show a PDF's own font while typing.

Fonts inside PDFs often lack the tables Windows needs to use them on the screen. The letter shapes
are kept as they are, and the missing tables are written anew under a private name.
"""
from hashlib import sha1
from struct import calcsize, pack, unpack_from

import pymupdf as pdf

known = {}
LETTERS = [*range(0x20, 0x7f), *range(0xa0, 0x250), *range(0x370, 0x530), *range(0x1e00, 0x1f00), *range(0x2010, 0x2045), *range(0x20a0, 0x20c1),
           0x2116, 0x2122, 0x2126, *range(0x2190, 0x2194), 0x2212, 0x221e, 0x2248, 0x2260, 0x2264, 0x2265, 0x25a0, 0x25a1, 0x25aa, 0x25ab,
           0x25cf, 0x25e6, 0x2713, 0xfb01, 0xfb02]


def tables_of(data):
    if data[:4] in (b"\0\1\0\0", b"true", b"OTTO"):
        found = {}
        for n in range(unpack_from(">H", data, 4)[0]):
            tag, _, start, size = unpack_from(">4sLLL", data, 12+16*n)
            found[tag] = data[start:start+size]
        return found
    if data[:1] == b"\1" and data[1:2] == b"\0":
        return {b"CFF ": data}
    raise ValueError("This kind of font can't be shown.")


def number(value):
    if -107 <= value <= 107:
        return bytes([value+139])
    if 108 <= value <= 1131:
        return bytes([(value-108 >> 8)+247, value-108 & 255])
    if -1131 <= value <= -108:
        return bytes([(-value-108 >> 8)+251, -value-108 & 255])
    return pack(">Bh", 28, max(-32768, min(32767, value)))


def index(items):
    if not items:
        return b"\0\0"
    places = [1]
    for item in items:
        places.append(places[-1]+len(item))
    return pack(">HB", len(items), 4)+b"".join(pack(">L", p) for p in places)+b"".join(items)


class Pen(pdf.mupdf.FzPathWalker2):
    """Writes a letter shape as drawing steps."""
    def __init__(self):
        super().__init__()
        for name in ("moveto", "lineto", "curveto", "closepath"):
            getattr(self, "use_virtual_"+name)()
        self.steps, self.at = [], (0, 0)

    def step(self, code, *points):
        out = b""
        for x, y in zip(points[::2], points[1::2]):
            spot = round(x), round(y)
            out += number(spot[0]-self.at[0])+number(spot[1]-self.at[1])
            self.at = spot
        self.steps.append(out+bytes([code]))

    def moveto(self, ctx, x, y):
        self.step(21, x, y)

    def lineto(self, ctx, x, y):
        self.step(5, x, y)

    def curveto(self, ctx, *points):
        self.step(8, *points)

    def closepath(self, ctx):
        pass


def modern(font, count=None):
    """A Type 1 font, as LaTeX uses, in the compact form that Windows and PDF/A accept. Glyph numbers stay the same."""
    count = min(font.glyph_count, count or 65535)
    shapes, scale = [], pdf.mupdf.fz_scale(1000, 1000)
    for glyph in range(count):
        pen, wide = Pen(), number(round(pdf.mupdf.fz_advance_glyph(font.this, glyph, 0)*1000))
        try:
            path = pdf.mupdf.fz_outline_glyph(font.this, glyph, scale)
            if path.m_internal:
                pdf.mupdf.fz_walk_path(path, pen, pen.m_internal)
        except Exception:
            pen.steps = []
        shapes.append(wide+b"".join(pen.steps)+b"\x0e")
    start = b"\1\0\4\4"+index([b"MHFont"])
    text, shared = index([b"g%d" % n for n in range(1, count)]), index([])
    charset = b"\2"+pack(">HH", 391, count-2) if count > 1 else b"\0"
    private = number(0)+b"\x14"+number(0)+b"\x15"
    wide = lambda value: b"\x1d"+pack(">l", value)
    facts = lambda a, b, c: b"".join(number(v) for v in (-300, -400, 1500, 1200))+b"\5"+wide(a)+b"\x0f"+wide(b)+b"\x11"+wide(len(private))+wide(c)+b"\x12"
    base = len(start)+len(index([facts(0, 0, 0)]))+len(text)+len(shared)
    shape_list = index(shapes)
    return start+index([facts(base, base+len(charset), base+len(charset)+len(shape_list))])+text+shared+charset+shape_list+private


def character_map(glyphs):
    """Characters to glyph numbers, in the two forms Windows reads."""
    pairs = sorted(glyphs.items())
    groups = []
    for char, glyph in pairs:
        if groups and groups[-1][1]+1 == char and groups[-1][2]+char-groups[-1][0] == glyph:
            groups[-1][1] = char
        else:
            groups.append([char, char, glyph])
    small = [g for g in groups if g[1] < 0xffff]+[[0xffff, 0xffff, 0]]
    count = len(small)
    power = 1
    while power*2 <= count:
        power *= 2
    body = pack(">HHHH", count*2, power*2, power.bit_length()-1, (count-power)*2)
    body += b"".join(pack(">H", g[1]) for g in small)+b"\0\0"+b"".join(pack(">H", g[0]) for g in small)
    body += b"".join(pack(">H", (g[2]-g[0]) & 0xffff) for g in small)+b"\0\0"*count
    four = pack(">HHH", 4, len(body)+6, 0)+body
    twelve = pack(">HHLLL", 12, 0, 16+12*len(groups), 0, len(groups))+b"".join(pack(">LLL", *g) for g in groups)
    return pack(">HHHHLHHL", 0, 2, 3, 1, 20, 3, 10, 20+len(four))+four+twelve


def names(family):
    texts = {1: family, 2: "Regular", 3: family, 4: family, 5: "Version 1.0", 6: family}
    records, store = b"", b""
    for key, text in texts.items():
        value = text.encode("utf-16-be")
        records += pack(">HHHHHH", 3, 1, 0x409, key, len(value), len(store))
        store += value
    return pack(">HHH", 0, len(texts), 6+len(records))+records+store


def rebuild(font, family, glyphs=None, data=None):
    """A complete font file with the same letter shapes. glyphs says which shape belongs to which character."""
    data = data or font.buffer
    parts = {b"CFF ": modern(font)} if data[:2] == b"%!" or data[:1] == b"\x80" else tables_of(data)
    marked = glyphs is not None
    if not marked:
        glyphs = {char: glyph for char in LETTERS if (glyph := font.has_glyph(char))}
    if not glyphs:
        raise ValueError("The font has no readable letters.")
    count = font.glyph_count
    if b"head" in parts:
        unit = unpack_from(">H", parts[b"head"], 18)[0]
    else:
        unit = 1000
        parts[b"head"] = pack(">LLLLHHQQhhhhHHhhh", 0x10000, 0x10000, 0, 0x5f0f3cf5, 3, unit, 0, 0, -200, -300, 1200, 1000, 0, 6, 2, 0, 0)
    up, down = round(font.ascender*unit), round(-font.descender*unit)
    up, down = (up, down) if up > unit*.4 else (round(unit*.9), round(unit*.25))
    if b"maxp" not in parts:
        parts[b"maxp"] = pack(">LH", 0x5000, count)
    if b"hmtx" not in parts or b"hhea" not in parts:
        wide = {glyph: round(font.glyph_advance(char)*unit) for char, glyph in glyphs.items()}
        parts[b"hmtx"] = b"".join(pack(">Hh", wide.get(n, unit//2), 0) for n in range(count))
        parts[b"hhea"] = pack(">LhhhHhhhhhhhhhhhH", 0x10000, up, -down, 0, unit, 0, 0, unit, 1, 0, 0, 0, 0, 0, 0, 0, count)
    # The same height rules for every font, so lines sit where the page has them.
    head = bytearray(parts[b"hhea"])
    head[4:10] = pack(">hhh", up, -down, 0)
    parts[b"hhea"] = bytes(head)
    # On the screen each file is a family of its own. In a PDF, bold and italic stay marked.
    bold, italic = (marked and word in family.casefold() for word in ("bold", "italic"))
    parts[b"head"] = parts[b"head"][:8]+b"\0\0\0\0"+parts[b"head"][12:44]+pack(">H", bold+2*italic)+parts[b"head"][46:]
    chars = [c for c in glyphs if c < 0xffff]
    if not marked or b"OS/2" not in parts:
        parts[b"OS/2"] = pack(">HhHHHhhhhhhhhhhh10sLLLL4sHHHhhhHHLLhhHHH", 4, unit//2, 700 if bold else 400, 5, 0, unit//2, unit//2, 0, unit//10, unit//2, unit//2, 0, unit//3,
                              unit//20, unit//4, 0, b"\0"*10, 1, 0, 0, 0, b"MHPE", 32*bold+italic or 64, min(chars), max(chars), up, -down, 0, up, down, 1, 0,
                              unit//2, round(unit*.7), 0, 32, 1)
    parts[b"cmap"], parts[b"name"] = character_map(glyphs), names(family)
    parts[b"post"] = pack(">LlhhLLLLL", 0x30000, 0, -unit//10, unit//20, 0, 0, 0, 0, 0)
    keep = (b"cmap", b"head", b"hhea", b"hmtx", b"maxp", b"name", b"OS/2", b"post", b"CFF ", b"glyf", b"loca", b"cvt ", b"fpgm", b"prep")
    used = sorted(tag for tag in parts if tag in keep)
    power = 1
    while power*2 <= len(used):
        power *= 2
    out = (b"OTTO" if b"CFF " in parts else b"\0\1\0\0")+pack(">HHHH", len(used), power*16, power.bit_length()-1, (len(used)-power)*16)
    place, body = len(out)+16*len(used), b""
    for tag in used:
        table = parts[tag]
        padded = table+b"\0"*(-len(table) % 4)
        total = sum(unpack_from(f">{len(padded)//4}L", padded)) & 0xffffffff
        out += tag+pack(">LLL", total, place+len(body), len(table))
        body += padded
    return out+body


def family(font=None, code=None):
    """The name to use on the screen for a font, or None when it can't be shown."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QFontDatabase
    key = code
    if font:
        key = sha1(font.buffer).hexdigest()[:16]
    if key not in known:
        known[key] = None
        try:
            name = f"MH Page Font {len(known)}"
            number = QFontDatabase.addApplicationFontFromData(QByteArray(rebuild(font or pdf.Font(code), name)))
            found = QFontDatabase.applicationFontFamilies(number) if number >= 0 else []
            known[key] = found[0] if found else None
        except Exception:
            pass
    return known[key]


assert calcsize(">HhHHHhhhhhhhhhhh10sLLLL4sHHHhhhHHLLhhHHH") == 96
