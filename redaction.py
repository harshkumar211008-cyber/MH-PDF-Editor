"""Delete parts of a page without moving what stays.

MuPDF forgets the width of a deleted letter unless that letter starts a text command, so the rest of the line
slides to the left. Before deleting, every letter therefore gets a command of its own, which draws exactly the
same. Afterwards the letters are put together again.
"""
import re

import pymupdf as pdf

NAME = rb"(?:[^()\\]|\\.)"
STRING = rb"\((?:"+NAME+rb"|\((?:"+NAME+rb"|\((?:"+NAME+rb"|\("+NAME+rb"*+\))*+\))*+\))*+\)"
SHOWN = STRING+rb"|<[0-9A-Fa-f\s]*+>"
ARRAY = rb"\[(?:[\s\d.+-]|"+SHOWN+rb")*+\]"
END = rb"(?![^\s\[(<>/%])"
SKIP = rb"%[^\r\n]*+|(?<!\S)BI\s.*?\sID\s.*?\sEI(?!\S)"
SHOW = re.compile(rb"(?P<array>"+ARRAY+rb")\s*TJ"+END+rb"|(?P<one>"+SHOWN+rb")\s*Tj"+END+rb"|"+SKIP+rb"|"+SHOWN
                  + rb"|/(?P<font>[^\s/\[\]()<>%]+)\s+[\d.+-]+\s+Tf"+END+rb"|(?<![^\s\])>])(?P<state>[qQ])"+END, re.S)
RUN = re.compile(rb"(?P<run>(?:(?:"+ARRAY+rb"\s*TJ"+END+rb"|(?:"+SHOWN+rb")\s*Tj"+END+rb")\s*)+)|"+SKIP+rb"|"+SHOWN, re.S)
PART = re.compile(SHOWN+rb"|[\d.+-]+", re.S)
ESCAPE = re.compile(rb"\\([0-7]{1,3}|\r\n|.)|\r\n?", re.S)
PLAIN = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f", b"\n": b"", b"\r": b"", b"\r\n": b""}
LARGE = 1_500_000       # Bytes of drawing commands. Beyond this, letters are not taken apart one by one.


def content(string):
    """The bytes inside a PDF string."""
    if string[:1] == b"<":
        digits = b"".join(string[1:-1].split())
        return bytes.fromhex((digits+b"0"*(len(digits) % 2)).decode())

    def plain(m):
        if m[1] is None:
            return b"\n"
        return bytes([int(m[1], 8) & 255]) if m[1][:1].isdigit() and m[1][0] < 56 else PLAIN.get(m[1], m[1])
    return ESCAPE.sub(plain, string[1:-1])


def apart(data, wide=None, state=None):
    """Give every letter its own command. wide: {font name: bytes for each letter}."""
    wide, state = wide or {}, state if state is not None else [None]

    def letters(string):
        size = wide.get(state[-1])
        if not size:
            return [string]
        raw = content(string)
        return [b"<"+raw[n:n+size].hex().encode()+b">" for n in range(0, len(raw), size)]

    def change(m):
        if m["font"]:
            state[-1] = m["font"]
        elif m["state"] == b"q":
            state.append(state[-1])
        elif m["state"] == b"Q" and len(state) > 1:
            state.pop()
        elif m["array"] is not None or m["one"] is not None:
            out = []
            for part in PART.findall(m["array"] or m["one"]):
                out += [letter+b"Tj" for letter in letters(part)] if part[:1] in b"(<" else [b"["+part+b"]TJ"]
            return b" "+b" ".join(out)+b" "
        return m[0]
    return SHOW.sub(change, data)


def joinable(a, b):
    return a[:1] == b[:1] and a[:1] in b"(<" and not re.search(rb"\\[0-7]{1,2}\)$|\r\)$", a)


def together(data):
    """The opposite of apart."""
    def change(m):
        if m["run"] is None:
            return m[0]
        out, group = [], []
        for part in PART.findall(m["run"]):
            if group and not joinable(group[-1], part):
                out.append(group)
                group = []
            group.append(part)
        out.append(group)
        return b"["+b" ".join(g[0][:1]+b"".join(p[1:-1] for p in g)+g[0][-1:] if len(g) > 1 else b"".join(g) for g in out)+b"] TJ "
    return RUN.sub(change, data)


def rewrite(page, split):
    doc, state = page.parent, [None]
    fonts = {}
    for _, _, kind, _, name, encoding, owner in page.get_fonts(full=True):
        size = 1 if kind != "Type0" else 2 if encoding in ("Identity-H", "Identity-V") else 0
        fonts.setdefault(owner, {})[name.encode("latin-1", "replace")] = size
    own = page.get_contents()
    for xref in dict.fromkeys([*own, *(x[0] for x in page.get_xobjects())]):
        data = doc.xref_stream(xref) or b""
        if split:
            wide = {} if len(data) > LARGE else fonts.get(0, {}) if xref in own else {**fonts.get(0, {}), **fonts.get(xref, {})}
            new = apart(data, wide, state if xref in own else None)
        else:
            new = together(data)
        if new != data:
            doc.update_stream(xref, new)


def apply(page, images, graphics, text=pdf.PDF_REDACT_TEXT_REMOVE):
    """Like page.apply_redactions, and everything else stays exactly where it was."""
    rewrite(page, True)
    done = page.apply_redactions(images=images, graphics=graphics, text=text)
    rewrite(page, False)
    return done
