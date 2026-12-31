"""Movable marks, stored as standard PDF annotations with a private description.

Every PDF viewer shows them. This editor can also move, resize, restyle or delete them later.
All boxes passed in and out use displayed page points, like the rest of the editor.
"""
from html import escape
import json
import re

import pymupdf as pdf

import joined
import fonts
from functools import lru_cache
from pathlib import Path

KEY = "MHObject"
SHAPES = ("Draw", "Line", "Arrow", "Box", "Oval", "Highlight", "Whiteout", "Tick")
EMPTY = "\u2610\u25a1\u25a2\u25fb\u25fd\u2b1c\u2751\u2752\u274f\u2750\u25cb\uf06f\uf0a8\uf071\uf072\uf0a1"      # Characters that are printed as an empty box or circle.
TICKS = ("Tick", "Cross", "Dot")
PICTURES = ("Image", "Sign", "Stamp")
FAMILIES = {"Helvetica": "sans-serif", "Times": "serif", "Courier": "monospace"}
BASELINES = {}
MARKUP = {"Highlight": "add_highlight_annot", "Underline": "add_underline_annot",
          "Strike": "add_strikeout_annot"}


def hexcolor(color):
    return "#" + "".join(f"{round(max(0, min(1, c))*255):02x}" for c in color)


@lru_cache(maxsize=1)
def system_families():
    from PySide6.QtGui import QFontDatabase
    registry = fonts.installed()
    return [name for name in QFontDatabase.families() if name not in FAMILIES
            and fonts.plain(name) in registry and not name.startswith("@")
            and Path(registry[fonts.plain(name)]).is_file()]


def text_options(meta):
    family = meta["family"]
    if family in FAMILIES:
        return {"css": text_css(meta)}
    if family not in system_families():
        raise ValueError("This font is unavailable. Choose another font.")
    archive, rules = pdf.Archive(), []
    for bold, italic in ((False,False),(True,False),(False,True),(True,True)):
        path = fonts.installed().get(fonts.plain(fonts.variant(family,bold,italic)))
        if not path and not bold and not italic:
            path = fonts.installed()[fonts.plain(family)]
        if not path or not Path(path).is_file():
            continue
        filename = f"face{len(rules)}.ttf"
        archive.add((Path(path).read_bytes(),filename))
        rules.append(f"@font-face {{font-family:LocalFace;src:url({filename});"
                     f"font-weight:{'bold' if bold else 'normal'};font-style:{'italic' if italic else 'normal'};}}")
    return {"archive":archive,"css":"".join(rules)+text_css(meta)}


def text_css(meta):
    return ("body {margin:0;padding:0;line-height:1.25;"
            f"color:{hexcolor(meta['color'])};font-family:{FAMILIES.get(meta['family'],'LocalFace')};"
            f"font-size:{meta['size']}px;font-weight:{'bold' if meta['bold'] else 'normal'};"
            f"font-style:{'italic' if meta['italic'] else 'normal'};}}")


def split_words(meta, width):
    """Break words that are wider than the box, such as long links."""
    font = (pdf.Font(fontfile=fonts.installed()[fonts.plain(meta["family"])]) if meta["family"] not in FAMILIES
            else pdf.Font({"Helvetica": "helv", "Times": "tiro", "Courier": "cour"}[meta["family"]]))
    scale = meta["size"]*(1.08 if meta["bold"] else 1.01)
    size = lambda c: max(font.glyph_advance(ord(c)), .5 if not c.isascii() else 0)*scale
    def fit(match):
        word, used, out = match[0], 0, []
        if any("\u0590" <= c <= "\u109f" for c in word) or sum(map(size, word)) <= width-1:
            return word
        for c in word:
            if used+size(c) > width-1 and out:
                out.append("\n")
                used = 0
            out.append(c)
            used += size(c)
        return "".join(out)
    return re.sub(r"\S+", fit, meta["text"].expandtabs(4))


def text_markup(meta, width=None):
    text = split_words(meta, width) if width else meta["text"]
    if meta.get("rich"):
        # Keep offsets in the original string when a long word gains line breaks.
        styles = {}
        for start,length,local in meta["rich"]:
            for i in range(max(0,start),min(start+length,len(meta["text"]))):
                styles[i] = local
        pieces, active, offset = [], None, 0
        for i,c in enumerate(text):
            if c=="\n" and meta["text"][offset:offset+1]!="\n":
                pieces.append("<br>")
                continue
            style = styles.get(offset,{})
            if style!=active:
                if active is not None:
                    pieces.append("</span>")
                bold = "bold" if style.get("bold",meta["bold"]) else "normal"
                italic = "italic" if style.get("italic",meta["italic"]) else "normal"
                decoration = "underline" if style.get("underline") else "none"
                pieces.append(f'<span style="font-weight:{bold};font-style:{italic};text-decoration:{decoration}">')
                active = style
            pieces.append("<br>" if c=="\n" else "&#160;" if c==" " and (not i or text[i-1].isspace()) else escape(c))
            offset += 1
        return "".join(pieces)+"</span>"
    lines = []
    for line in text.expandtabs(4).split("\n"):
        # Keep leading and repeated spaces while still allowing words to wrap.
        line = escape(line).replace("  ", "&#160; ")
        lines.append("&#160;" + line[1:] if line.startswith(" ") else line or "&#160;")
    return "<br>".join(lines)


def measure(meta, width=None):
    """Return the size needed by a text mark, wrapping at an optional width."""
    if not meta["text"].strip():
        raise ValueError("Enter some text first.")
    with pdf.open() as scratch:
        page = scratch.new_page(width=max(width or 6000, 1), height=14000)
        spare, _ = page.insert_htmlbox(page.rect, text_markup(meta, width), **text_options(meta), scale_low=1)
        if spare < 0:
            raise ValueError("This text is too long. Split it into smaller blocks.")
        right = max((span["bbox"][2] for block in page.get_text("dict")["blocks"]
                     for line in block.get("lines", []) for span in line["spans"]), default=1)
        return (width or right + 3), max(meta["size"], 14000 - spare + 1)


def baseline(meta):
    """How far below the top of a text mark its first line of letters stands."""
    key = meta["family"], meta["bold"], meta["italic"]
    if key not in BASELINES:
        with artwork({**meta, "kind": "Text", "text": "x", "size": 100, "wrap": False}, 400, 300) as source:
            BASELINES[key] = source[0].get_text("dict")["blocks"][0]["lines"][0]["spans"][0]["origin"][1]/100
    return BASELINES[key]*meta["size"]


def artwork(meta, width, height, image=None):
    """Draw one mark on its own page."""
    source = pdf.open()
    page = source.new_page(width=max(width, 1), height=max(height, 1))
    kind = meta["kind"]
    if kind == "Table":
        from grid_editor import draw
        draw(page,meta)
        return source
    if kind == "Text":
        joined.insert(page, page.rect, text_markup(meta, width if meta.get("wrap") else None), meta["text"], **text_options(meta), scale_low=0)
        return source
    if kind in PICTURES:
        page.insert_image(page.rect, stream=image, keep_proportion=False)
        return source
    color, stroke = meta["color"], meta.get("width", 2)
    edge = stroke/2 + .5
    inner = page.rect + (edge, edge, -edge, -edge)
    if kind == "Highlight":
        page.draw_rect(page.rect, color=None, fill=color, fill_opacity=.4, width=0)
    elif kind == "Whiteout":
        page.draw_rect(page.rect, color=None, fill=(1, 1, 1), width=0)
    elif kind == "Box":
        page.draw_rect(inner, color=color, width=stroke)
    elif kind == "Oval":
        page.draw_oval(inner, color=color, width=stroke)
    elif kind == "Tick":
        spots = [[page.rect.x0+x*page.rect.width, page.rect.y0+y*page.rect.height] for x, y in
                 (((.12, .54), (.4, .82), (.88, .18)) if meta.get("mark", "Tick") == "Tick" else ((.17, .17), (.83, .83), (.83, .17), (.17, .83)))]
        thick = .13*min(page.rect.width, page.rect.height)
        if meta.get("mark", "Tick") == "Tick":
            page.draw_polyline(spots, color=color, width=thick, lineCap=1, lineJoin=1)
        elif meta.get("mark", "Tick") == "Cross":
            page.draw_line(*spots[:2], color=color, width=thick, lineCap=1)
            page.draw_line(*spots[2:], color=color, width=thick, lineCap=1)
        else:
            page.draw_oval(page.rect + (page.rect.width*.2, page.rect.height*.2, -page.rect.width*.2, -page.rect.height*.2), color=None, fill=color, width=0)
    else:
        pad = shape_pad(kind, stroke)
        area = page.rect + (pad, pad, -pad, -pad)
        points = [pdf.Point(area.x0 + x*area.width, area.y0 + y*area.height) for x, y in meta["points"]]
        if kind == "Draw":
            if len(points) == 1:
                points *= 2
            page.draw_polyline(points, color=color, width=stroke, lineCap=1, lineJoin=1)
        else:
            start, end = points[0], points[-1]
            if kind == "Arrow" and abs(end - start) > .1:
                direction = (end - start).unit
                head = max(8, stroke*4)
                side = pdf.Point(-direction.y, direction.x) * (head*.42)
                base = end - direction*head
                page.draw_line(start, base, color=color, width=stroke)
                page.draw_polyline([end, base + side, base - side], color=color, fill=color, width=.1, closePath=True)
            else:
                page.draw_line(start, end, color=color, width=stroke, lineCap=1)
    return source


def shape_pad(kind, stroke):
    return max(8, stroke*4)*.45 + 1 if kind == "Arrow" else stroke/2 + 1


def refresh(doc):
    """Drop cached pages after raw edits. Pages fetched earlier must be fetched again."""
    doc._reset_page_refs()


def display_matrix(page):
    """PDF coordinates to displayed page points, for any rotation and crop."""
    area, matrix = pdf.mupdf.FzRect(), pdf.mupdf.FzMatrix()
    pdf.mupdf.pdf_page_transform(page._pdf_page(), area, matrix)
    return pdf.Matrix(matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f)


def pdf_rect(page, box):
    """Convert a displayed box to an annotation rectangle."""
    rect = (pdf.Rect(box) * ~display_matrix(page)).normalize()
    return "[" + " ".join(f"{v:.4f}".rstrip("0").rstrip(".") for v in rect) + "]"


def set_appearance(doc, page, xref, meta, width, height, image=None):
    """Create a form XObject for the mark and make it the annotation's appearance."""
    index = page.number
    with artwork(meta, width, height, image) as source:
        scratch = doc.new_page(width=source[0].rect.width, height=source[0].rect.height)
        form = scratch.show_pdf_page(scratch.rect, source, 0)
        doc._delete_page(doc.page_count - 1)
    turn = {0: "[1 0 0 1 0 0]", 90: "[0 1 -1 0 0 0]",
            180: "[-1 0 0 -1 0 0]", 270: "[0 -1 1 0 0 0]"}[meta["turn"]]
    doc.xref_set_key(form, "Matrix", turn)
    doc.xref_set_key(xref, "AP", f"<</N {form} 0 R>>")
    return doc[index]


def write_meta(doc, xref, meta):
    doc.xref_set_key(xref, KEY, pdf.get_pdf_str(json.dumps(meta)))
    text = meta.get("text") or ""
    doc.xref_set_key(xref, "Contents", pdf.get_pdf_str(text))


def annotation_refs(doc, page):
    """The page's annotation list as raw references, whichever way it is stored."""
    kind, value = doc.xref_get_key(page.xref, "Annots")
    if kind == "xref":
        value = doc.xref_object(int(value.split()[0]), compressed=True)
    words = value.strip("[] \n").split() if kind in ("array", "xref") else []
    return [int(words[i]) for i in range(0, len(words)-2, 3)]


def set_refs(doc, page, refs):
    doc.xref_set_key(page.xref, "Annots", "[" + " ".join(f"{x} 0 R" for x in refs) + "]" if refs else "null")


def read(doc, xref):
    """Return the description of one of our marks, or None for any other annotation."""
    kind, value = doc.xref_get_key(xref, KEY)
    if kind != "string":
        return None
    try:
        meta = json.loads(value)
        return meta if isinstance(meta, dict) and meta.get("kind") else None
    except ValueError:
        return None


def add(doc, page, meta, box, image=None):
    """Place a new mark and return its xref."""
    box = pdf.Rect(box)
    if box.is_empty or box.is_infinite:
        raise ValueError("Drag a larger area.")
    meta = {**meta, "turn": page.rotation}
    xref = doc.get_new_xref()
    doc.update_object(xref, f"<</Type/Annot/Subtype/Stamp/F 4/P {page.xref} 0 R/Rect {pdf_rect(page, box)}>>")
    page = set_appearance(doc, page, xref, meta, box.width, box.height, image)
    write_meta(doc, xref, meta)
    set_refs(doc, page, annotation_refs(doc, page) + [xref])
    refresh(doc)
    return xref


def bounds(doc, page, xref):
    kind, value = doc.xref_get_key(xref, "Rect")
    rect = pdf.Rect([float(v) for v in value.strip("[] ").split()])
    return (rect * display_matrix(page)).normalize()


def place(doc, page, xref, box, restyle=None):
    """Move or resize a mark, optionally changing its text, color or stroke."""
    meta = read(doc, xref)
    if meta is None:
        raise ValueError("This item can’t be moved here.")
    old, box = bounds(doc, page, xref), pdf.Rect(box)
    if box.width < 1 or box.height < 1:
        raise ValueError("Choose a larger size.")
    changed = {**meta, **(restyle or {})}
    resized = abs(box.width - old.width) > .01 or abs(box.height - old.height) > .01
    if changed["kind"] == "Text" and (resized or restyle):
        restyled = changed.get("rich")!=meta.get("rich") or any(changed[k] != meta[k] for k in ("text", "size", "family", "bold", "italic"))
        wrap = abs(box.width - old.width) > .01 or changed.get("wrap")
        if abs(box.width - old.width) > .01:
            changed["wrap"] = True
        if restyled or resized:
            width, height = measure(changed, box.width if wrap else None)
            box = pdf.Rect(box.x0, box.y0, box.x0 + width, box.y0 + height)
    if changed != meta or (resized and meta["kind"] not in PICTURES):
        if meta["kind"] in PICTURES:
            raise ValueError("Pictures can be moved and resized.")
        changed["turn"] = page.rotation
        page = set_appearance(doc, page, xref, changed, box.width, box.height)
        write_meta(doc, xref, changed)
    doc.xref_set_key(xref, "Rect", pdf_rect(page, box))
    refresh(doc)


def remove(doc, page, xref):
    """Remove one of our marks or any other annotation, with its pop-up."""
    if read(doc, xref) is None:
        annotation = page.load_annot(xref)
        if annotation is None:
            raise ValueError("This item no longer exists.")
        page.delete_annot(annotation)
        return
    set_refs(doc, page, [ref for ref in annotation_refs(doc, page) if ref != xref])
    refresh(doc)


def copy_to(doc, source, xref, target, box):
    """Duplicate a mark. The appearance is shared, so pictures aren't stored twice."""
    new = doc.get_new_xref()
    doc.update_object(new, doc.xref_object(xref, compressed=True))
    doc.xref_set_key(new, "P", f"{target.xref} 0 R")
    doc.xref_set_key(new, "Rect", pdf_rect(target, box))
    set_refs(doc, target, annotation_refs(doc, target) + [new])
    refresh(doc)
    return new


def turned(doc, xref, meta, rotation, made):
    """The mark's appearance for a page with another rotation. The picture itself is shared."""
    if rotation == meta["turn"]:
        return None
    if rotation not in made:
        source = int(doc.xref_get_key(xref, "AP/N")[1].split()[0])
        form = doc.get_new_xref()
        doc.update_object(form, doc.xref_object(source, compressed=True))
        doc.update_stream(form, doc.xref_stream(source))
        turn = {0: "[1 0 0 1 0 0]", 90: "[0 1 -1 0 0 0]", 180: "[-1 0 0 -1 0 0]", 270: "[0 -1 1 0 0 0]"}[rotation]
        doc.xref_set_key(form, "Matrix", turn)
        made[rotation] = form
    return made[rotation]


def spread(doc, index, xref, pages, group):
    """Put a mark at the same place on other pages. Copies share one group name."""
    meta = {**read(doc, xref), "set": group}
    page = doc[index]
    box, size, made = bounds(doc, page, xref), page.rect, {}
    write_meta(doc, xref, meta)
    count = 0
    for number in pages:
        if number == index:
            continue
        target = doc[number]
        # Copying refreshes the page list, so read what is needed from this page first.
        area, rotation = target.rect, target.rotation
        width, height = min(box.width, area.width), min(box.height, area.height)
        scale = min(width/box.width, height/box.height)
        width, height = box.width*scale, box.height*scale
        # Keep the same distance from the nearest edges when page sizes differ.
        x = area.width-(size.width-box.x1)-width if box.x0+box.x1 > size.width else box.x0
        y = area.height-(size.height-box.y1)-height if box.y0+box.y1 > size.height else box.y0
        x, y = max(0, min(x, area.width-width)), max(0, min(y, area.height-height))
        form = turned(doc, xref, meta, rotation, made)
        new = copy_to(doc, page, xref, target, pdf.Rect(x, y, x+width, y+height))
        if form:
            doc.xref_set_key(new, "AP", f"<</N {form} 0 R>>")
            write_meta(doc, new, {**meta, "turn": rotation})
        count += 1
    refresh(doc)
    return count


def remove_set(doc, group):
    """Remove every mark that was placed together. Returns how many there were."""
    count = 0
    for number in range(len(doc)):
        page = doc[number]
        refs = annotation_refs(doc, page)
        keep = [ref for ref in refs if (read(doc, ref) or {}).get("set") != group]
        if len(keep) != len(refs):
            count += len(refs)-len(keep)
            set_refs(doc, page, keep)
    refresh(doc)
    return count


def listing(doc, page):
    """Selectable items on a page, front to back: (xref, box, description or None, type)."""
    found = []
    skip = (pdf.PDF_ANNOT_POPUP, pdf.PDF_ANNOT_WIDGET, pdf.PDF_ANNOT_LINK, pdf.PDF_ANNOT_REDACT)
    for annotation in page.annots():
        if annotation.type[0] in skip:
            continue
        meta = read(doc, annotation.xref)
        found.append((annotation.xref, bounds(doc, page, annotation.xref), meta,
                      meta["kind"] if meta else annotation.type[1]))
    return found[::-1]


def shape(mode, points, color, width):
    """Describe a dragged shape and the box that encloses it."""
    points = [pdf.Point(p) for p in points]
    box = pdf.Rect(min(p.x for p in points), min(p.y for p in points),
                   max(p.x for p in points), max(p.y for p in points))
    meta = {"kind": mode, "color": list(color), "width": width}
    if mode in ("Draw", "Line", "Arrow"):
        meta["points"] = [[(p.x - box.x0)/box.width if box.width else .5,
                           (p.y - box.y0)/box.height if box.height else .5] for p in points]
        pad = shape_pad(mode, width)
        box = pdf.Rect(box.x0 - pad, box.y0 - pad, box.x1 + pad, box.y1 + pad)
    elif mode in ("Box", "Oval"):
        pad = width/2 + .5
        box = pdf.Rect(box.x0 - pad, box.y0 - pad, box.x1 + pad, box.y1 + pad)
    return meta, box


def printed_boxes(page):
    """Small empty boxes and circles printed on the page, where a person would put a tick."""
    turn, found = page.rotation_matrix, []
    def keep(box):
        if 5 <= box.width <= 40 and 5 <= box.height <= 40 and .7 < box.width/box.height < 1.45:
            found.append((box*turn).normalize())
    for drawing in page.get_cdrawings():
        keep(pdf.Rect(drawing["rect"]))
    for block in page.get_text("rawdict", flags=0)["blocks"]:
        for line in block["lines"]:
            for span in line["spans"]:
                for char in span["chars"]:
                    if char["c"] in EMPTY:
                        x0, _, x1, _ = char["bbox"]
                        side = min(x1-x0, span["size"])*.86
                        low, middle = char["origin"][1]+span["size"]*.06, (x0+x1)/2
                        keep(pdf.Rect(middle-side/2, low-side, middle+side/2, low))
    return found


def mark_text(page, mode, boxes, color):
    """Highlight, underline or strike the given word boxes as a standard annotation."""
    quads = [(pdf.Rect(box) * page.derotation_matrix).normalize().quad for box in boxes]
    annotation = getattr(page, MARKUP[mode])(quads=quads)
    annotation.set_colors(stroke=color)
    annotation.update()
    return annotation.xref


def flatten(doc, only_page=None):
    """Turn our marks into normal page content. Comments and form fields stay as they are."""
    others, found = {}, False
    pages = range(len(doc)) if only_page is None else [only_page]
    for page in doc:
        refs = annotation_refs(doc, page)
        if not refs:
            continue
        mine = [x for x in refs if page.number in pages and read(doc, x)]
        found |= bool(mine)
        others[page.number] = [x for x in refs if x not in mine]
        others[page.number, "mine"] = mine
    if not found:
        return False
    numbers = [key for key in others if isinstance(key, int)]
    for number in numbers:
        page = doc[number]
        set_refs(doc, page, others[number, "mine"])
        refresh(doc)
    page = None
    doc.bake(annots=True, widgets=False)
    for number in numbers:
        page = doc[number]
        set_refs(doc, page, others[number])
        refresh(doc)
    return True

