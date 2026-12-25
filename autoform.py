"""Find the places in a printed form where a person would write, and make fields there.

Looks for small boxes, blank lines, rows of dots or underscores, empty table cells and rows of
single-letter boxes. All positions are in displayed page points.
"""
from dataclasses import dataclass
import re

import pymupdf as pdf

import joined
import objects
import scanlines

BLANKS = "_.\u2026\u2025-\u2013\u2014"
LONGEST = 48


@dataclass
class Spot:
    kind: str           # "Checkbox" or "Text field"
    box: pdf.Rect
    name: str = ""
    letters: int = 0    # For a row of boxes with one letter each.
    lines: bool = False


def words_of(page):
    turn = page.rotation_matrix
    return [((pdf.Rect(w[:4])*turn).normalize(), joined.clean(w[4])) for w in page.get_text("words")]


def runs(page):
    """Rows of underscores or dots, as (box, height of the text)."""
    turn, found = page.rotation_matrix, []
    for block in page.get_text("rawdict", flags=0)["blocks"]:
        for line in block["lines"]:
            chars = [(c["c"], pdf.Rect(c["bbox"]), span["size"], c["origin"]) for span in line["spans"] for c in span["chars"]]
            text = "".join(c[0] if len(c[0]) == 1 else " " for c in chars)
            for match in re.finditer(r"(?:_ ?){4,}|(?:\. ?){8,}|(?:\u2026 ?){3,}", text):
                # Dots that lead to a page number belong to a table of contents.
                if match[0][0] != "_" and re.fullmatch(r"\s*[\divxlc]+\s*", text[match.end():], re.I):
                    continue
                part = [c for c in chars[match.start():match.end()] if c[0] != " "]
                size, base = part[0][2], part[0][3][1]
                box = pdf.Rect(part[0][1].x0, base-size*1.25, part[-1][1].x1, base-size*.02)
                found.append((box*turn).normalize())
    return found


def shapes(page):
    """Straight lines across the page, and rectangles, drawn on it."""
    turn, across, down, boxes = page.rotation_matrix, [], [], []
    def line(a, b):
        r = (pdf.Rect(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))*turn).normalize()
        if r.height <= 1.6 and r.width >= 8:
            across.append(r)
        elif r.width <= 1.6 and r.height >= 5:
            down.append(r)
    for drawing in page.get_drawings():
        dark = drawing.get("fill") and sum(drawing["fill"]) < 2.4
        for item in drawing["items"]:
            if item[0] == "l":
                line(item[1], item[2])
            elif item[0] in ("re", "qu"):
                r = pdf.Rect(item[1] if item[0] == "re" else item[1].rect).normalize()
                if min(r.width, r.height) <= 1.6:
                    line(r.tl, r.br if r.width > r.height else pdf.Point(r.x0, r.y1))
                elif not dark:
                    boxes.append((r*turn).normalize())
                    for a, b in ((r.tl, r.tr), (r.bl, r.br), (r.tl, r.bl), (r.tr, r.br)):
                        line(a, b)
    return merged(across, True), merged(down, False), boxes


def merged(lines, across):
    """Join pieces of the same line, because tables are often drawn cell by cell."""
    key = (lambda r: (round(r.y0/1.5), r.x0)) if across else (lambda r: (round(r.x0/1.5), r.y0))
    out = []
    for r in sorted(lines, key=key):
        last = out[-1] if out else None
        if last and across and abs(last.y0-r.y0) < 1.8 and r.x0 <= last.x1+1.2:
            last.x1 = max(last.x1, r.x1)
        elif last and not across and abs(last.x0-r.x0) < 1.8 and r.y0 <= last.y1+1.2:
            last.y1 = max(last.y1, r.y1)
        else:
            out.append(pdf.Rect(r))
    return out


def cells(across, down):
    """The closed cells made by crossing lines."""
    found = []
    for n, top in enumerate(across):
        cuts = sorted(d.x0 for d in down if d.y0 <= top.y0+2 and d.y1 >= top.y0+6 and top.x0-2 <= d.x0 <= top.x1+2)
        for a, b in zip(cuts, cuts[1:]):
            if b-a < 6:
                continue
            below = [r.y0 for r in across if r.y0 > top.y0+5 and r.x0 <= a+2 and r.x1 >= b-2]
            if not below:
                continue
            low = min(below)
            sides = [any(abs(d.x0-x) < 2 and d.y0 <= top.y0+2 and d.y1 >= low-2 for d in down) for x in (a, b)]
            if all(sides):
                found.append(pdf.Rect(a, top.y0, b, low))
    return found


def label_for(box, words, side):
    """The printed words that say what belongs in this place."""
    middle, tall = (box.y0+box.y1)/2, box.height
    row = [(r, t) for r, t in words if r.y0 < middle+2 < r.y1+3 or abs((r.y0+r.y1)/2-middle) < max(4, min(tall, 16)*.45)]
    left = sorted((r.x0, r.x1, t) for r, t in row if r.x1 <= box.x0+3)
    right = sorted((r.x0, r.x1, t) for r, t in row if r.x0 >= box.x1-3)
    def near(parts, start, step):
        out = []
        for x0, x1, text in parts[::step]:
            gap = start-x1 if step < 0 else x0-start
            if gap > (60 if not out else 14) or not text.strip(BLANKS+objects.EMPTY+" :") and out:
                break
            if text.strip(BLANKS+objects.EMPTY+" :"):
                out.append(text)
            start = x0 if step < 0 else x1
        return " ".join(out[::step])
    above = sorted((r.y0, r.x0, t) for r, t in words if box.y0-20 < r.y1 <= box.y0+3 and r.x0 < box.x1 and r.x1 > box.x0)
    under = sorted((r.y0, r.x0, t) for r, t in words if box.y1-2 <= r.y0 < box.y1+9 and r.x0 < box.x1 and r.x1 > box.x0)
    choices = {"right": near(right, box.x1, 1), "left": near(left, box.x0, -1),
               "above": " ".join(t for _, _, t in above), "under": " ".join(t for _, _, t in under)}
    for name in side:
        text = re.sub(r"\s+", " ", choices[name]).strip(" :*"+BLANKS+objects.EMPTY)
        if text:
            return text[:LONGEST].strip()
    return ""


def upright(page):
    """True if most words read from left to right as the page is shown."""
    good = bad = 0
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block["lines"]:
            count = sum(len(s["text"]) for s in line["spans"])
            if line["dir"][0] > .98:
                good += count
            else:
                bad += count
    return good >= bad


def find(page):
    """Every place to fill in, from top to bottom."""
    if page.rotation:
        # A copy with the turn worked into its content reads like any other page.
        with pdf.open() as copy:
            copy.insert_pdf(page.parent, from_page=page.number, to_page=page.number, widgets=False)
            copy[0].remove_rotation()
            return find(copy[0])
    if not upright(page):
        return []
    spots, dots = [], []
    scan = scanlines.is_scan(page)
    if scan:
        across, down, dots = scanlines.lines(page)
        across, down, boxes = merged(across, True), merged(down, False), []
        tight = [b for b in cells(across, down) if b.width <= 34 and b.height <= 40]
        # Specks on the paper are sometimes read as tiny or odd words.
        words = [(r, t) for r, t in scanlines.read(page, across+down, tight, dots) if r.height > 4 and re.search(r"\w", t.replace("_", ""))]
        # Dots that lead to a page number belong to a table of contents.
        dots = [d for d in dots if not any(re.fullmatch(r"\W?\d{1,4}\W?", t) and -3 < r.x0-d.x1 < 30 and r.y0-3 < d.y0 < r.y1+4 and
                                           not any(o.x0 > r.x1 and o.y0 < d.y0 < o.y1+4 and len(w) > 2 for o, w in words) for r, t in words)]
        letters = [r for r, t in words if len(t) > 2]
    else:
        across, down, boxes = shapes(page)
        words = words_of(page)
    inside = lambda box: [(r, t) for r, t in words if ((r.tl+r.br)/2) in box and t.strip(BLANKS+objects.EMPTY)]
    taken = lambda box: any((s.box & box).get_area() > .3*min(s.box.get_area(), box.get_area()) for s in spots if not (s.box & box).is_empty)
    page_area = page.rect.get_area()

    closed = []
    for box in cells(across, down)+boxes:
        if not any(abs(box.x0-b.x0)+abs(box.y0-b.y0)+abs(box.x1-b.x1)+abs(box.y1-b.y1) < 6 for b in closed):
            closed.append(box)

    # Rows of equal small boxes that touch: one letter in each.
    small = sorted((b for b in closed if 8 <= b.width <= 34 and 8 <= b.height <= 40 and b.width < b.height*1.9 and not inside(b)), key=lambda b: (round(b.y0/2), b.x0))
    rows = []
    for box in small:
        last = rows[-1][-1] if rows else None
        if last and abs(last.y0-box.y0) < 2 and abs(last.y1-box.y1) < 2 and abs(box.x0-last.x1) < 1.6 and abs(box.width-last.width) < 1.6:
            rows[-1].append(box)
        else:
            rows.append([box])
    used = []
    stacked = lambda row: any(other is not row and len(other) == len(row) and abs(other[0].x0-row[0].x0) < 2 and
                              min(abs(other[0].y0-row[0].y1), abs(row[0].y0-other[0].y1)) < 2 for other in rows)
    for row in rows:
        if len(row) >= 3 and not stacked(row):
            area = pdf.Rect(row[0].tl, row[-1].br)
            spots.append(Spot("Text field", area, label_for(area, words, ("left", "above", "right")), letters=len(row)))
            used += row

    # Single small boxes: something to tick.
    for box in [b for b in closed if b.width <= 24 and b.height <= 24 and .7 < b.width/b.height < 1.45 and not any((r & b).get_area() > .6*b.get_area() for r in letters if not (r & b).is_empty)] if scan else objects.printed_boxes(page):
        if 5 <= min(box.width, box.height) and max(box.width, box.height) <= 24 and not inside(box) and not taken(box):
            if any((box & u).get_area() > .3*box.get_area() for u in used if not (box & u).is_empty):
                continue
            # The O inside a printed word is not a box: letters stand close to it on both sides.
            if scan and all(any(-4 < gap < 1.6+box.height*.3 and r.y0 < box.y1 and r.y1 > box.y0 for r, _ in words
                                for gap in [box.x0-r.x1 if side else r.x0-box.x1]) for side in (0, 1)):
                continue
            text = label_for(box, words, ("right", "left", "above"))
            if text:
                spots.append(Spot("Checkbox", pdf.Rect(box), text))

    # Larger empty boxes and table cells.
    for box in sorted(closed, key=lambda b: b.get_area()):
        if box.width < 28 or box.height < 11 or box.get_area() > page_area*.45 or taken(box):
            continue
        if any(b is not box and b.get_area() < box.get_area()*.9 and (b & box).get_area() > b.get_area()*.8 for b in closed if not (b & box).is_empty):
            continue                    # A frame around other boxes.
        held = inside(box)
        room = box+(1.5, 1.5, -1.5, -1.5)
        if held:
            # Only a small label in the top left corner still leaves room to write.
            low = max(r.y1 for r, _ in held)
            if low > box.y0+min(16, box.height*.5) or box.y1-low < 12:
                continue
            name = " ".join(t for _, t in held).strip(" :*")[:LONGEST]
            room.y0 = low
        else:
            name = heading(box, closed, inside) or label_for(box, words, ("left", "above"))
            if not name and box.height > 60:
                continue
        spots.append(Spot("Text field", room, name, lines=room.height > 34))

    # Dots and underscores.
    for box in [pdf.Rect(d.x0, d.y0-14, d.x1, d.y0-1) for d in dots] if scan else runs(page):
        if box.width >= 18 and not taken(box):
            spots.append(Spot("Text field", box, label_for(box, words, ("left", "under", "right", "above"))))

    # Single lines to write on.
    for line in across:
        if line.width < 30 or any(abs(d.x0-x) < 3 and d.y0-3 < line.y0 < d.y1+3 for d in down for x in (line.x0, line.x1)):
            continue
        over = [r for r, _ in words if r.x0 < line.x1-1 and r.x1 > line.x0+1 and r.y0 < line.y0-2 and r.y1 > line.y0-9]
        if over:
            continue                    # An underlined word or heading.
        ceiling = max([r.y1 for r, _ in words if r.x0 < line.x1-1 and r.x1 > line.x0+1 and r.y1 <= line.y0-8]+
                      [r.y0 for r in across if r.y0 < line.y0-8 and r.x0 < line.x1 and r.x1 > line.x0]+[line.y0-17])
        box = pdf.Rect(line.x0, max(ceiling, line.y0-17), line.x1, line.y0-.4)
        # A line across the whole page is a divider, unless words lead up to it.
        wide = line.width > page.rect.width*.6
        name = label_for(box, words, ("left",) if wide else ("left", "under"))
        above = [s for s in spots if s.kind == "Text field" and abs(s.box.x1-line.x1) < 4 and 0 < line.y0-s.box.y1 < 34]
        if not name and above:
            name = above[-1].name       # More lines for the same answer.
        if name and box.height >= 10 and not taken(box):
            spots.append(Spot("Text field", box, name))
    spots.sort(key=lambda s: (round(s.box.y1/9), s.box.x0))
    return spots


def heading(box, closed, inside):
    """The words at the top of the column and at the start of the row of a table cell."""
    parts = []
    for beside in (lambda b, c: abs(b.x0-c.x0) < 3 and abs(b.x1-c.x1) < 3 and abs(b.y1-c.y0) < 3,
                   lambda b, c: abs(b.y0-c.y0) < 3 and abs(b.y1-c.y1) < 3 and abs(b.x1-c.x0) < 3):
        cell, text = box, ""
        for _ in range(200):
            cell = next((b for b in closed if b is not cell and beside(b, cell)), None)
            if cell is None:
                break
            text = " ".join(t for _, t in inside(cell)) or text
        if text:
            parts.append(text)
    return " ".join(parts)[:LONGEST].strip(" :*")


def add(doc, pages, tick=None):
    """Add a field at every place found. Returns how many, on how many pages, and how many scans were straightened."""
    used = {w.field_name for page in doc for w in page.widgets()}
    count = touched = straight = 0
    for number, index in enumerate(pages):
        if tick and tick(number, index) is False:
            raise ValueError("Stopped. Nothing was changed.")
        page = doc[index]
        if scanlines.is_scan(page) and not objects.annotation_refs(doc, page):
            straight += scanlines.straighten(page)
            page = doc[index]
        turn = page.rotation_matrix
        present = [(w.rect*turn).normalize() for w in page.widgets()]
        spots = [s for s in find(page) if not any(s.box.intersects(p) for p in present)]
        for spot in spots:
            base = re.sub(r"[.\s]+", " ", spot.name).strip() or ("Box" if spot.kind == "Checkbox" else "Field")
            name, n = base, 2
            while name in used:
                name, n = f"{base} {n}", n+1
            used.add(name)
            make(page, spot, name)
        count += len(spots)
        touched += bool(spots)
    return count, touched, straight


def make(page, spot, name):
    box = pdf.Rect(spot.box)
    field = pdf.Widget()
    field.field_name, field.field_label = name, spot.name or name
    if spot.kind == "Checkbox":
        side = min(box.width, box.height)*.94
        middle = (box.tl+box.br)/2
        box = pdf.Rect(middle.x-side/2, middle.y-side/2, middle.x+side/2, middle.y+side/2)
        field.field_type, field.field_value = pdf.PDF_WIDGET_TYPE_CHECKBOX, "Off"
        field.text_fontsize = 0
    else:
        field.field_type, field.field_value = pdf.PDF_WIDGET_TYPE_TEXT, ""
        field.text_fontsize = 10 if spot.lines else max(6, min(12, round(box.height*.62)))
        if spot.letters:
            field.text_maxlen = spot.letters
            field.field_flags = pdf.PDF_TX_FIELD_IS_COMB
        elif spot.lines:
            field.field_flags = pdf.PDF_TX_FIELD_IS_MULTILINE
    # No border and no color: the printed form already shows where to write.
    field.border_width, field.border_color, field.fill_color = 0, None, None
    field.text_color = (.06, .12, .35)
    field.rect = box*page.derotation_matrix
    page.add_widget(field)
    if page.rotation:
        page.parent.xref_set_key(field.xref, "MK/R", str(page.rotation))
        page.load_widget(field.xref).update()
