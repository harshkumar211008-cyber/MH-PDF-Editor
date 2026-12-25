"""Give pages another paper size. Nothing is drawn again: text stays text and pictures keep their quality."""
import json
import re

import pymupdf as pdf

import objects

MM = 72/25.4
PAPERS = {"A4": (210, 297), "A3": (297, 420), "A5": (148, 210), "Letter": (215.9, 279.4), "Legal": (215.9, 355.6)}
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)")
PLACE = re.compile(r"\[\s*(\d+)\s+0\s+R\s*/(XYZ|FitH|FitBH|FitV|FitBV|FitR)\b([^\[\]]*)\]")


def name(width, height):
    """What people call this size, given in points."""
    small, large = sorted((width/MM, height/MM))
    for title, (w, h) in PAPERS.items():
        if abs(small-w) < 2 and abs(large-h) < 2:
            return title+(" landscape" if width > height else "")
    return f"{width/MM:.0f} × {height/MM:.0f} mm"


def summary(doc):
    """The sizes in use and how many pages have each, most used first."""
    found = {}
    for page in doc:
        title = name(page.rect.width, page.rect.height)
        found[title] = found.get(title, 0)+1
    return sorted(found.items(), key=lambda item: -item[1])


def text(values):
    return " ".join(f"{v:.5f}".rstrip("0").rstrip(".") if abs(v) > 1e-5 else "0" for v in values)


def value_of(doc, xref, key):
    kind, value = doc.xref_get_key(xref, key)
    seen = 0
    while kind == "xref" and seen < 5:
        value = doc.xref_object(int(value.split()[0]), compressed=True)
        kind, seen = "array" if value.lstrip().startswith("[") else "dict" if value.lstrip().startswith("<<") else "xref", seen+1
    return kind, value


def move_points(value, zoom, dx, dy):
    """Move every x and y in an array, also in an array of arrays."""
    turn = [0]

    def change(m):
        turn[0] += 1
        return text([float(m[0])*zoom+(dx if turn[0] % 2 else dy)])
    return NUMBER.sub(change, value)


def inherited(doc, xref, key):
    """A value of the item itself or of the form field it belongs to."""
    for _ in range(12):
        kind, value = doc.xref_get_key(xref, key)
        if kind != "null":
            return kind, value
        kind, value = doc.xref_get_key(xref, "Parent")
        if kind != "xref":
            break
        xref = int(value.split()[0])
    return "null", ""


def move_annotation(doc, xref, zoom, dx, dy):
    for key in ("Rect", "QuadPoints", "Vertices", "L", "CL", "InkList"):
        kind, value = value_of(doc, xref, key)
        if kind == "array" and " R" not in value:
            doc.xref_set_key(xref, key, move_points(value, zoom, dx, dy))
    kind, value = value_of(doc, xref, "RD")
    if kind == "array":
        doc.xref_set_key(xref, "RD", NUMBER.sub(lambda m: text([float(m[0])*zoom]), value))
    kind, value = inherited(doc, xref, "DA")
    if kind == "string" and zoom != 1:
        doc.xref_set_key(xref, "DA", pdf.get_pdf_str(re.sub(r"([\d.]+)(\s+Tf)", lambda m: text([float(m[1])*zoom])+m[2], value)))
    meta = objects.read(doc, xref)
    if meta and zoom != 1:
        for key in ("size", "width"):
            if isinstance(meta.get(key), (int, float)):
                meta[key] = round(meta[key]*zoom, 2)
        doc.xref_set_key(xref, objects.KEY, pdf.get_pdf_str(json.dumps(meta)))


def move_patterns(doc, page, matrix):
    """Patterns are placed on the paper itself, so they don't follow the content on their own."""
    kind, value = value_of(doc, page.xref, "Resources")
    if kind != "dict":
        return
    if "/Pattern" not in value:
        return
    holder = doc.get_new_xref()
    doc.update_object(holder, value)
    kind, patterns = value_of(doc, holder, "Pattern")
    if kind != "dict":
        return
    fresh = []
    for title, number in re.findall(r"/([^\s/<>\[\]()]+)\s+(\d+)\s+0\s+R", patterns):
        copy = doc.get_new_xref()
        doc.update_object(copy, "<<>>")
        doc.xref_copy(int(number), copy)
        kind, old = value_of(doc, copy, "Matrix")
        old = pdf.Matrix(*map(float, NUMBER.findall(old))) if kind == "array" else pdf.Matrix(1, 1)
        doc.xref_set_key(copy, "Matrix", f"[{text(old*matrix)}]")
        fresh.append(f"/{title} {copy} 0 R")
    doc.xref_set_key(holder, "Pattern", "<<"+"".join(fresh)+">>")
    doc.xref_set_key(page.xref, "Resources", f"{holder} 0 R")


def move_targets(doc, moves):
    """Links and bookmarks that lead to a spot on a page. moves: {page xref: (zoom, dx, dy)}"""
    def change(m):
        if int(m[1]) not in moves:
            return m[0]
        zoom, dx, dy = moves[int(m[1])]
        parts = m[3].split()
        shift = {"XYZ": (dx, dy, None), "FitH": (dy,), "FitBH": (dy,), "FitV": (dx,), "FitBV": (dx,), "FitR": (dx, dy, dx, dy)}[m[2]]
        out = [text([float(v)*zoom+s]) if s is not None and NUMBER.fullmatch(v) else v for v, s in zip(parts, shift)]
        return f"[{m[1]} 0 R/{m[2]} {' '.join(out+parts[len(out):])}]"
    for xref in range(1, doc.xref_length()):
        if doc.xref_is_stream(xref):
            continue
        old = doc.xref_object(xref, compressed=True)
        if "/XYZ" in old or "/Fit" in old:
            new = PLACE.sub(change, old)
            if new != old:
                doc.update_object(xref, new)


def fit(doc, pages, size, direction="keep", grow=True, margin=0, tick=None):
    """Put pages on paper of size (width, height in points). Returns how many pages changed.

    direction is keep, portrait or landscape. With grow the content is made larger or smaller to fill the paper,
    otherwise it keeps its size in the middle.
    """
    moves, seen, changed = {}, set(), 0
    for done, number in enumerate(pages):
        if tick and tick(done, number) is False:
            raise ValueError("Stopped. Nothing was changed.")
        page = doc[number]
        shown = page.rect
        small, large = sorted(size)
        lying = shown.width > shown.height+1 if direction == "keep" else direction == "landscape"
        width, height = (large, small) if lying else (small, large)
        if abs(shown.width-width) < .6 and abs(shown.height-height) < .6 and not (margin and grow):
            continue
        if width-2*margin < 36 or height-2*margin < 36:
            raise ValueError("The margin is too large for this paper.")
        annots = value_of(doc, page.xref, "Annots")[1]
        if "<<" in annots:
            raise ValueError(f"Page {number+1} stores its comments or links in an unusual way, so its size can’t be changed safely.")
        page.wrap_contents()
        page = doc[number]
        area = (page.rect*~objects.display_matrix(page)).normalize()        # What is visible, in the page's own coordinates.
        if page.rotation in (90, 270):
            width, height = height, width
        zoom = min((width-2*margin)/area.width, (height-2*margin)/area.height) if grow else 1
        dx, dy = (width-area.width*zoom)/2-area.x0*zoom, (height-area.height*zoom)/2-area.y0*zoom
        matrix = pdf.Matrix(zoom, 0, 0, zoom, dx, dy)
        move_patterns(doc, page, matrix)
        before, after = doc.get_new_xref(), doc.get_new_xref()
        for xref, data in ((before, f"q {text(matrix)} cm {text((area.x0, area.y0, area.width, area.height))} re W n\n"), (after, "\nQ\n")):
            doc.update_object(xref, "<<>>")
            doc.update_stream(xref, data.encode())
        doc.xref_set_key(page.xref, "Contents", "["+" ".join(f"{x} 0 R" for x in [before, *page.get_contents(), after])+"]")
        for key in ("CropBox", "TrimBox", "BleedBox", "ArtBox", "UserUnit", "Thumb"):
            doc.xref_set_key(page.xref, key, "null")
        for key in ("MediaBox", "CropBox"):
            doc.xref_set_key(page.xref, key, f"[0 0 {text((width, height))}]")
        for xref in map(int, re.findall(r"(\d+)\s+0\s+R", annots)):
            if xref not in seen:
                seen.add(xref)
                move_annotation(doc, xref, zoom, dx, dy)
        moves[page.xref] = zoom, dx, dy
        changed += 1
    if moves:
        move_targets(doc, moves)
        objects.refresh(doc)
    return changed
