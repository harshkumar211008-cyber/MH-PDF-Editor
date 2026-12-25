"""Hindi and similar text that can be searched, copied and edited again.

In these scripts letters join into new shapes, and a PDF normally stores only the shapes. Here the
real letters are stored beside each word (ActualText), which PDF readers use for finding and copying.
Every word is read back before it is stored.
"""
from difflib import SequenceMatcher
import re

import pymupdf as pdf

LETTERS = "\u0900-\u0dff"
JOINED = re.compile(f"[{LETTERS}]")
RIGHT_TO_LEFT = re.compile("[\u0590-\u08ff]")
MOVE = re.compile(rb"(-?[\d.]+)\s+(-?[\d.]+)\s+T[dD]\b")
STEP = re.compile(rb"/(\S+)\s+([\d.]+)\s+Tf|\[[^\]]*\]\s*TJ")
VIRAMA = "\u094d\u09cd\u0a4d\u0acd\u0b4d\u0bcd\u0c4d\u0ccd\u0d4d"
SIGN = "\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962\u0963\u0981-\u0983\u09bc-\u09d7\u09e2\u09e3\u0a01-\u0a03\u0a3c-\u0a51\u0a70\u0a71\u0a81-\u0a83\u0abc-\u0acd\u0b01-\u0b03\u0b3c-\u0b57\u0b82\u0bbe-\u0bd7\u0c00-\u0c04\u0c3c-\u0c56\u0c81-\u0c83\u0cbc-\u0cd6\u0d00-\u0d03\u0d3b-\u0d57"
# One letter group as people see it: joined consonants with their vowel signs.
CLUSTER = re.compile(f"(?:[^{SIGN}][{VIRAMA}](?=[^{SIGN}]))*[^{SIGN}][{SIGN}\u200c\u200d]*")


def clean(text):
    """The reader can list a vowel sign twice in files made by Word or Edge. It never comes twice in a row."""
    return re.sub(f"([{SIGN}])\\1+", r"\1", text)


def find(page, words):
    """Boxes of the words on a page, for joined letters that the normal search misses."""
    wanted = clean(words).split()
    if not wanted or not JOINED.search(words):
        return []
    on_page = [(pdf.Rect(w[:4]), clean(w[4])) for w in page.get_text("words")]
    found = []
    for n in range(len(on_page)-len(wanted)+1):
        part = on_page[n:n+len(wanted)]
        text = [w for _, w in part]
        if (wanted[0] in text[0] if len(wanted) == 1 else
                text[0].endswith(wanted[0]) and text[1:-1] == wanted[1:-1] and text[-1].startswith(wanted[-1])):
            found += [box for box, _ in part]
    return found


def forms_after(page, box, html, options):
    before = {x[0] for x in page.get_xobjects()}
    result = page.insert_htmlbox(box, html, **options)
    return result, [x[0] for x in page.get_xobjects() if x[0] not in before]


def insert(page, box, html, text, **options):
    """Like page.insert_htmlbox, and keeps the words of text readable."""
    if not JOINED.search(text) or RIGHT_TO_LEFT.search(text):
        return page.insert_htmlbox(box, html, **options)
    result, forms = forms_after(page, box, html, options)
    if result[0] < 0:
        return result
    try:
        # Tried out on a page of its own, so a long document takes no longer than a short one.
        with pdf.open() as scratch:
            sheet = scratch.new_page(width=page.mediabox.width, height=page.mediabox.height)
            sheet.set_rotation(page.rotation)
            _, copies = forms_after(sheet, box, html, options)
            plain = [scratch.xref_stream(form) for form in copies]
            tag(scratch, copies, text)
            if plain == [page.parent.xref_stream(form) for form in forms]:
                for form, copy, old in zip(forms, copies, plain):
                    if scratch.xref_stream(copy) != old:
                        page.parent.update_stream(form, scratch.xref_stream(copy))
    except (ValueError, IndexError, RuntimeError):
        pass        # The text looks right either way.
    return result


def characters(doc, xref):
    """{glyph number: character} of a font, from its own table."""
    table = doc.xref_get_key(xref, "ToUnicode")
    data = doc.xref_stream(int(table[1].split()[0])).decode("latin-1") if table[0] == "xref" else ""
    known = {}
    for part in re.findall(r"beginbfrange(.*?)endbfrange", data, re.S):
        for low, high, first in re.findall(r"<(\w+)>\s*<(\w+)>\s*<(\w{4})>", part):
            known.update((n, chr(int(first, 16)+n-int(low, 16))) for n in range(int(low, 16), int(high, 16)+1))
    for part in re.findall(r"beginbfchar(.*?)endbfchar", data, re.S):
        known.update((int(code, 16), bytes.fromhex(char).decode("utf-16-be", "replace")) for code, char in re.findall(r"<(\w+)>\s*<((?:\w{4})+)>", part))
    return known


def widths(doc, xref):
    """{glyph number: how far it moves the next one, in thousandths of the size}"""
    inner = re.search(r"(\d+) 0 R", doc.xref_get_key(xref, "DescendantFonts")[1] or "")
    if not inner:
        return {}
    kind, value = doc.xref_get_key(int(inner[1]), "W")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    found = {}
    for first, several, last, same in re.findall(r"(\d+)\s*(?:\[([^\]]*)\]|\s(\d+)\s+(-?[\d.]+))", value.strip()[1:-1]):
        if last:
            found.update((n, float(same)) for n in range(int(first), int(last)+1))
        else:
            found.update((int(first)+n, float(w)) for n, w in enumerate(several.split()))
    return found


def fonts_of(doc, form):
    """{name inside the form: (its characters, whether it draws joined letters, its number)}"""
    kind, value = doc.xref_get_key(form, "Resources/Font")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    fonts = {name.encode(): (characters(doc, int(xref)), int(xref)) for name, xref in re.findall(r"/(\S+?)\s+(\d+) 0 R", value or "")}
    return {name: (known, any(JOINED.match(c) for c in known.values()), xref) for name, (known, xref) in fonts.items()}


def split(piece):
    """Glyph codes in brackets, and the adjustments between them."""
    pieces = []
    for part in re.findall(rb"<[0-9a-fA-F]+>|-?[\d.]+", piece[1:piece.rindex(b"]")]):
        pieces += [b"<"+part[n:n+4]+b">" for n in range(1, len(part)-1, 4)] if part[:1] == b"<" else [b" "+part+b" "]
    return pieces


def span(word, data):
    return b" /Span <</ActualText <"+("\ufeff"+word).encode("utf-16-be").hex().encode()+b">>> BDC "+data+b" EMC"


def in_order(data, size, wide):
    """[(x, y, glyph)] from left to right and where the last move and the pen ended, or None when that isn't possible.

    An accent can be drawn before the letter below it. Readers take the step back for a new line.
    """
    shapes, x, y, at, pen = [], 0, 0, 0, 0
    for step in re.finditer(rb"\[[^\]]*\]\s*TJ", data):
        between = data[at:step.start()]
        moves = MOVE.findall(between)
        for move in moves:
            x, y = x+float(move[0]), y+float(move[1])
        if MOVE.sub(b"", between).strip():
            return None
        pen, at = x if moves else pen, step.end()
        for part in split(step[0]):
            if part[:1] == b"<":
                code = int(part[1:-1], 16)
                if code not in wide:
                    return None
                shapes.append((pen, y, part))
                pen += wide[code]*size/1000
            else:
                pen -= float(part)*size/1000
    return sorted(shapes, key=lambda s: s[0]), (x, y, pen)


def segments(chars, word, gather):
    """[(first shape, end, letters or None)]: None where the shapes already say their letters."""
    found, a, b = [], 0, 0
    for at, start, size in SequenceMatcher(None, chars, list(word), autojunk=False).get_matching_blocks():
        letters = word[b:start]
        if at > a:
            groups = CLUSTER.findall(letters)
            if "".join(groups) != letters or len(groups) != at-a:
                groups = list(letters)
            if len(groups) == at-a:
                found += [(a+n, a+n+1, group) for n, group in enumerate(groups)]
            else:
                found.append((a, at, letters))
        elif letters and found:         # Letters without a shape go with the one before.
            first, end, own = found.pop()
            if own is None:
                if end-1 > first:
                    found.append((first, end-1, None))
                first, own = end-1, word[b-1]
            found.append((first, end, own+letters))
        elif letters:
            return [(0, len(chars), word)]
        if size:
            found.append((at, at+size, None))
        a, b = at+size, start+size
    # A vowel sign drawn before its letter goes together with that letter.
    n = 0
    while gather and n < len(found)-1:
        first, end, own = found[n]
        after, stop, letters = found[n+1]
        if own != "":
            n += 1
        elif letters is None and stop-after > 1:
            found[n:n+2] = [(first, after+1, chars[after]), (after+1, stop, None)]
        else:
            found[n:n+2] = [(first, stop, chars[after] if letters is None else letters)]
    return found


def ordered(data, word, known, size, wide, way):
    """A word drawn from left to right, with its letters beside the shapes that need them."""
    result = in_order(data, size, wide)
    if not result:
        return None
    shapes, end = result
    chars = [known.get(int(part[1:-1], 16), "\0") for _, _, part in shapes]
    out, last = [], (0, 0)
    for first, stop, letters in [(0, len(shapes), word)] if way == 3 else segments(chars, word, way == 2):
        drawn = []
        for x, y, part in shapes[first:stop]:
            drawn.append(b"%.5f %.5f Td [%s]TJ" % (x-last[0], y-last[1], part))
            last = x, y
        out.append(b" ".join(drawn) if letters is None else span(letters, b" ".join(drawn)))
    # Whatever follows continues from the same place as before.
    return b" "+b" ".join(out)+b" %.5f %.5f Td [%.3f]TJ " % (end[0]-last[0], end[1]-last[1], (end[0]-end[2])*1000/size)


def middle(piece, word, known):
    """Tag only the shapes that don't say which letters they are."""
    pieces = split(piece)
    drawn = [n for n, part in enumerate(pieces) if part[:1] == b"<"]
    chars = [known.get(int(pieces[n][1:-1], 16)) for n in drawn]
    if "".join(c or "\0" for c in chars) == word:
        return piece
    first = last = 0
    while first < min(len(chars), len(word)) and chars[first] == word[first]:
        first += 1
    while last < min(len(chars), len(word))-first and chars[-1-last] == word[-1-last]:
        last += 1
    if first+last == len(chars):        # Some letters have no shape of their own. They go with the one before.
        first, last = (first-1, last) if first else (0, last-1)
    start = drawn[first] if first else 0
    stop = drawn[len(chars)-last] if last else len(pieces)
    show = lambda some: b"["+b"".join(some)+b"]TJ" if some else b""
    return show(pieces[:start])+span(word[first:len(word)-last], show(pieces[start:stop]))+b" "+show(pieces[stop:])


def words_for(runs, text):
    """[(the word that each joined piece draws, the whole word around it)], or None when they don't line up.

    runs holds the letters of plain pieces, and None for joined ones.
    """
    found, at = [], 0
    for n, plain in enumerate(runs):
        if plain is None:
            while at < len(text) and text[at].isspace():
                at += 1
            around = re.match(r"\S*", text[at:])[0]
            after = re.match(r"\S*", runs[n+1])[0] if n+1 < len(runs) and runs[n+1] else ""
            size = around.find(after, 1) if after else len(around)
            if size < 1:
                return None
            start = at
            while start and not text[start-1].isspace():
                start -= 1
            found.append((around[:size], re.match(r"\S*", text[start:])[0]))
            at += size
            continue
        for char in "".join(plain.split()):
            while at < len(text) and text[at].isspace():
                at += 1
            if text[at:at+1] != char:
                return None
            at += 1
    return found if not text[at:].strip() else None


def restore(page, text):
    """Store the letters of text beside the shapes of a page that lost them."""
    doc, contents = page.parent, page.get_contents()
    if len(contents) != 1 or not JOINED.search(text) or RIGHT_TO_LEFT.search(text):
        return
    fonts = {f[4].encode(): characters(doc, f[0]) for f in page.get_fonts(full=True)}
    numbers = {f[4].encode(): f[0] for f in page.get_fonts(full=True)}
    fonts = {name: (known, any(JOINED.match(c) for c in known.values()), numbers[name]) for name, known in fonts.items()}
    old = doc.xref_stream(contents[0])

    def copy():
        one = pdf.open()
        one.insert_pdf(doc, from_page=page.number, to_page=page.number, links=False, annots=False)
        return one
    try:
        tag_stream(doc, contents[0], fonts, text, copy)
    except (ValueError, IndexError, RuntimeError):
        doc.update_stream(contents[0], old)


def tag(doc, forms, text):
    for form in forms:
        if b" Tf" in (doc.xref_stream(form) or b""):
            tag_stream(doc, form, fonts_of(doc, form), text, lambda: pdf.open("pdf", doc.tobytes()))


def tag_stream(doc, form, fonts, text, reopen):
    """Mark the words in one drawing stream. reopen gives a copy of the document to read them back from."""
    if any(f[1] for f in fonts.values()):
        data = doc.xref_stream(form)
        font, size, runs, places, several = None, 0, [], [], set()
        for step in STEP.finditer(data):
            if step[1]:
                font, size = step[1], float(step[2])
                continue
            known, joined, xref = fonts.get(font, ({}, False, 0))
            start, end = step.span()
            jumps = [float(m[2]) for m in MOVE.finditer(data, places[-1][1], start)] if places else []
            if joined and runs and runs[-1] is None and all(abs(y) < size*.6 for y in jumps):      # An accent above the same word is a piece of its own.
                places[-1] = places[-1][0], end, *places[-1][2:]
                several.add(len(places)-1)
            elif joined:
                places.append((start, end, known, size, xref))
                runs.append(None)
            else:
                runs.append("".join(known.get(int(code[1:-1], 16), "\0") for code in split(step[0]) if code[:1] == b"<"))
        words = words_for(runs, text)
        if not words:
            return          # Without a sure match, nothing is written.

        wide = {xref: widths(doc, xref) for xref in {p[4] for p in places}}

        def write(ways):
            out, at = [], 0
            for n, ((start, end, known, size, xref), (word, _), way) in enumerate(zip(places, words, ways)):
                piece, made = data[start:end], None
                if way == 0 and n not in several:
                    made = middle(piece, word, known)
                else:
                    made = ordered(piece, word, known, size, wide[xref], way)
                out += [data[at:start], made or span(word, piece)]
                at = end
            doc.update_stream(form, b"".join(out)+data[at:])

        # Words need different marks to be read back right, so each keeps the first way that works.
        best = [None]*len(words)
        for way in range(4):
            write([way if old is None else old for old in best])
            with reopen() as copy:
                got = {w for page in copy for w in page.get_text().split()}
            best = [way if old is None and whole in got else old for old, (_, whole) in zip(best, words)]
            if None not in best:
                break
        write([1 if way is None else way for way in best])
