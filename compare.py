"""Compare two PDFs and build a side-by-side report of what changed."""
from collections import Counter
from difflib import SequenceMatcher

import pymupdf as pdf

OLD, NEW, LOOK = (.86, .2, .22), (0, .55, .4), (.95, .6, .1)
LONG = 6000


def words(page):
    """Displayed boxes and text of the words, in reading order."""
    turn = page.rotation_matrix
    return [(w[4].replace("\xa0", " ").strip(), (pdf.Rect(w[:4])*turn).normalize()) for w in page.get_text("words") if w[4].strip("\xa0 ")]


def alike(a, b):
    total = sum(a.values())+sum(b.values())
    return 2*sum((a & b).values())/total if total else 1


LINK = (.28, .25, .82)


def visual_key(page):
    """Match textless pages by a small rendered thumbnail, never by position alone."""
    factor = 160/max(page.rect.width, page.rect.height, 1)
    return page.rect.width, page.rect.height, page.get_pixmap(matrix=pdf.Matrix(factor,factor)).digest


def link_target(link):
    """Return a plain label, without following the destination."""
    if link.get("uri"):
        return link["uri"]
    if link.get("nameddest") or link.get("name"):
        return str(link.get("nameddest") or link["name"])
    target = link.get("file", "")
    if link.get("page", -1) >= 0:
        target += f" Page {link['page']+1}"
        point = link.get("to")
        if isinstance(point, pdf.Point):
            target += f" at {point.x:.2f}, {point.y:.2f}"
        if link.get("zoom"):
            target += f" (zoom {link['zoom']})"
    elif link.get("to"):
        target += " "+str(link["to"])
    return target.strip() or f"Action {link['kind']}"


NOTE = (.02, .40, .57)


def link_changes(old, new):
    def items(page):
        for link in page.get_links():
            yield link["from"], link["kind"], link_target(link)
    return annotation_changes(old, new, items)


def note_changes(old, new):
    def items(page):
        for note in page.annots(types=[pdf.PDF_ANNOT_TEXT]):
            yield note.rect, note.type[0], note.info.get("content") or ""
    return annotation_changes(old, new, items)


def annotation_changes(old, new, items):
    def index(page):
        groups = {}
        if page is not None:
            for rect, kind, text in items(page):
                box = (rect*page.rotation_matrix).normalize()
                key = tuple(round(v, 1) for v in box)
                groups.setdefault(key, Counter())[(kind, text)] += 1
        return groups
    before, after = index(old), index(new)
    changes = []
    for key in sorted(before.keys() | after.keys(), key=lambda r: (r[1], r[0])):
        a, b = before.get(key, Counter()), after.get(key, Counter())
        removed = sorted((a-b).elements())
        added = sorted((b-a).elements())
        for i in range(max(len(removed),len(added))):
            changes.append((pdf.Rect(key), removed[i][1] if i < len(removed) else None,
                            added[i][1] if i < len(added) else None))
    return changes


def pair_pages(old, new, keys=None):
    """Match pages by their text. Returns [(old number or None, new number or None)]."""
    left, right = ([" ".join(w[0] for w in page) for page in side] for side in (old, new))
    if keys:
        # Repeated captions cannot distinguish forms with different graphics.
        # Keep unique text as the primary anchor and render only ambiguous pages.
        def identity(text, key):
            return (text, key) if key is not None else text
        left = [identity(value, key) for value,key in zip(left,keys["old"])]
        right = [identity(value, key) for value,key in zip(right,keys["new"])]
    first = 0
    while first < min(len(left), len(right)) and left[first] == right[first]:
        first += 1
    last = 0
    while last < min(len(left), len(right))-first and left[-1-last] == right[-1-last]:
        last += 1
    pairs = [(n, n) for n in range(first)]
    a, b, c, d = first, len(left)-last, first, len(right)-last
    parts = [("replace", a, b, c, d)] if (b-a)*(d-c) <= 40000 else [
        (tag, a+i, a+j, c+k, c+m) for tag, i, j, k, m in SequenceMatcher(None, left[a:b], right[c:d], autojunk=False).get_opcodes()]
    for tag, a, b, c, d in parts:
        if tag == "equal":
            pairs += list(zip(range(a, b), range(c, d)))
            continue
        rows, cols = b-a, d-c
        if not rows or not cols or rows*cols > 40000:
            both = min(rows, cols)
            pairs += list(zip(range(a, a+both), range(c, c+both)))
            pairs += [(n, None) for n in range(a+both, b)]+[(None, n) for n in range(c+both, d)]
            continue
        one, two = [Counter(w[0] for w in p) for p in old[a:b]], [Counter(w[0] for w in p) for p in new[c:d]]
        best = [[0]*(cols+1) for _ in range(rows+1)]
        # Prefer exact scan matches, but still pair a revised scan if
        # there is no better candidate. Empty word lists alone all tie.
        def similarity(i, j, x, y):
            u, v = left[a+i], right[c+j]
            if isinstance(u, tuple) and isinstance(v, tuple) and u[0] == v[0] and u != v:
                return .30
            return alike(x, y)
        score = [[similarity(i, j, x, y)
                  for j,y in enumerate(two)] for i,x in enumerate(one)]
        for i in reversed(range(rows)):
            for j in reversed(range(cols)):
                together = score[i][j]+best[i+1][j+1] if score[i][j] > .25 or rows == cols == 1 else -1
                best[i][j] = max(best[i+1][j], best[i][j+1], together)
        i = j = 0
        while i < rows or j < cols:
            if i < rows and j < cols and best[i][j] == score[i][j]+best[i+1][j+1] and (score[i][j] > .25 or rows == cols == 1):
                pairs.append((a+i, c+j))
                i, j = i+1, j+1
            elif i < rows and (j == cols or best[i][j] == best[i+1][j]):
                pairs.append((a+i, None))
                i += 1
            else:
                pairs.append((None, c+j))
                j += 1
    return pairs+[(len(old)-n, len(new)-n) for n in range(last, 0, -1)]


def text_marks(old, new, pairs, step=lambda: None):
    """Changed words. Text that only moved to the next page is not a change."""
    marks = {"old": {}, "new": {}}
    count = {"removed": 0, "added": 0, "changed": 0}
    groups, group = [], []
    for a, b in pairs+[(None, None)]:
        same = a is not None and b is not None and [w[0] for w in old[a]] == [w[0] for w in new[b]]
        if same or (a, b) == (None, None):
            if group:
                groups.append(group)
            group = []
        else:
            group.append((a, b))
            size = sum(len(old[x]) if x is not None else 0 for x, _ in group)
            if size > LONG and a is not None and b is not None:
                groups.append(group)
                group = []
    for group in groups:
        step()
        one = [(text, a, box) for a, _ in group if a is not None for text, box in old[a]]
        two = [(text, b, box) for _, b in group if b is not None for text, box in new[b]]
        # The same word in the same place is no change, whatever order the files store their text in.
        spots = {}
        for a, b in group:
            if a is not None and b is not None:
                for text, box in new[b]:
                    spots.setdefault((a, text), []).append(box)
        near = lambda p, q: abs(p.x0-q.x0) < 1.5 and abs(p.y0-q.y0) < 1.5
        still_old = {n for n, (text, a, box) in enumerate(one) if any(near(box, q) for q in spots.get((a, text), ()))}
        spots = {}
        for a, b in group:
            if a is not None and b is not None:
                for text, box in old[a]:
                    spots.setdefault((b, text), []).append(box)
        still_new = {n for n, (text, b, box) in enumerate(two) if any(near(box, q) for q in spots.get((b, text), ()))}
        for tag, i, j, k, m in SequenceMatcher(None, [w[0] for w in one], [w[0] for w in two], autojunk=max(len(one), len(two)) > LONG*2).get_opcodes():
            if tag == "equal":
                continue
            gone = [one[n] for n in range(i, j) if n not in still_old]
            fresh = [two[n] for n in range(k, m) if n not in still_new]
            if not gone and not fresh:
                continue
            count["changed" if gone and fresh else "removed" if gone else "added"] += 1
            for side, items in (("old", gone), ("new", fresh)):
                for _, number, box in items:
                    marks[side].setdefault(number, []).append(box)
    return marks, count


def look_marks(a, b, hidden_a, hidden_b):
    """Boxes where pictures, lines or colors differ. Words are compared separately."""
    if abs(a.rect.width-b.rect.width) > 1 or abs(a.rect.height-b.rect.height) > 1:
        return []
    zoom = min(.8, 1800/max(a.rect.width, a.rect.height, 1))
    one, two = (p.get_pixmap(matrix=pdf.Matrix(zoom, zoom), colorspace=pdf.csRGB, alpha=False) for p in (a, b))
    if one.samples == two.samples or (one.width, one.height) != (two.width, two.height):
        return []
    wide, high, cell = one.width, one.height, 8
    x, y, stride = one.samples, two.samples, one.stride
    skip = set()
    for box in hidden_a+hidden_b:
        for r in range(int((box.y0*zoom-1)//cell), int((box.y1*zoom+1)//cell)+1):
            for c in range(int((box.x0*zoom-1)//cell), int((box.x1*zoom+1)//cell)+1):
                skip.add((r, c))
    changed = set()
    for r in range(-(-high//cell)):
        lines = range(r*cell, min(high, (r+1)*cell))
        if x[r*cell*stride:(lines[-1]+1)*stride] == y[r*cell*stride:(lines[-1]+1)*stride]:
            continue
        for c in range(-(-wide//cell)):
            if (r, c) in skip:
                continue
            total = 0
            for line in lines:
                at = line*stride+c*cell*3
                end = min(at+cell*3, line*stride+wide*3)
                p, q = x[at:end], y[at:end]
                if p != q:
                    total += sum(abs(m-n) for m, n in zip(p, q))
            if total > 900:
                changed.add((r, c))
    boxes = []
    while changed:
        # Join neighboring cells into one box.
        waiting, group = [changed.pop()], []
        while waiting:
            r, c = waiting.pop()
            group.append((r, c))
            for near in [(r+i, c+j) for i in (-2, -1, 0, 1, 2) for j in (-2, -1, 0, 1, 2)]:
                if near in changed:
                    changed.remove(near)
                    waiting.append(near)
        rs, cs = [g[0] for g in group], [g[1] for g in group]
        boxes.append(pdf.Rect(min(cs)*cell/zoom, min(rs)*cell/zoom, (max(cs)+1)*cell/zoom, (max(rs)+1)*cell/zoom))
    return boxes


def compare(old, new, progress=lambda done, total: None):
    """Return the differences between two open documents."""
    total = len(old)+len(new)
    pages, keys = {}, {}
    for side, doc, start in (("old", old, 0), ("new", new, len(old))):
        pages[side], keys[side] = [], []
        for n, page in enumerate(doc):
            pages[side].append(words(page))
            keys[side].append(None if pages[side][-1] else visual_key(page))
            if n % 10 == 0:
                progress(start+n, total*2)
    labels = {side: [" ".join(w[0] for w in page) for page in group]
              for side, group in pages.items()}
    repeated = {text for group in labels.values()
                for text, count in Counter(group).items() if text and count > 1}
    for side, doc in (("old", old), ("new", new)):
        for n, text in enumerate(labels[side]):
            if text in repeated:
                keys[side][n] = visual_key(doc[n])
    pairs = pair_pages(pages["old"], pages["new"], keys)
    marks, count = text_marks(pages["old"], pages["new"], pairs, lambda: progress(total, total*2))
    looks, links, notes = {}, {}, {}
    for n, (a, b) in enumerate(pairs):
        left = old[a] if a is not None else None
        right = new[b] if b is not None else None
        revisions = note_changes(left, right)
        if revisions:
            notes[a,b] = revisions
        targets = link_changes(left,right)
        if targets:
            links[a,b] = targets
        if a is not None and b is not None:
            # Ignore only words already highlighted as text revisions.
            found = look_marks(left, right, marks["old"].get(a, []), marks["new"].get(b, []))
            if found:
                looks[a, b] = found
        progress(total+n, total*2)
    changed = [(a, b) for a, b in pairs if a is None or b is None or a in marks["old"] or b in marks["new"] or (a, b) in looks or (a, b) in links or (a, b) in notes
               or old[a].rect.round() != new[b].rect.round()]
    return dict(pairs=pairs, marks=marks, count=count, looks=looks, links=links, notes=notes, changed=changed, same=len(pairs)-len(changed),
                scans=any(not p for p in pages["old"]+pages["new"]))


def join(boxes):
    """One mark for neighboring words on a line."""
    result = []
    for box in boxes:
        if result and abs(result[-1].y0-box.y0) < 2 and abs(result[-1].y1-box.y1) < 2 and -2 < box.x0-result[-1].x1 < box.height:
            result[-1] = result[-1] | box
        else:
            result.append(pdf.Rect(box))
    return result


def write(page, box, text, size, color=(.06, .13, .11), bold=False, align=0):
    from html import escape
    ink = "#"+"".join(f"{round(c*255):02x}" for c in color)
    page.insert_htmlbox(box, escape(text).replace("\n", "<br>"), scale_low=.5,
                        css=f"body{{margin:0;font-family:sans-serif;font-size:{size}px;color:{ink};font-weight:{'bold' if bold else 'normal'};text-align:{'center' if align else 'left'}}}")


def summary_lines(result):
    count = result["count"]
    lines = [f"{count[key]} {name}{'s' if count[key] != 1 else ''}" for key, name in
             (("changed", "changed passage"), ("added", "added passage"), ("removed", "removed passage")) if count[key]]
    looks = sum(map(len, result["looks"].values()))
    if looks:
        lines.append(f"{looks} picture or layout difference{'s' if looks != 1 else ''}")
    targets = sum(map(len, result["links"].values()))
    if targets:
        lines.append(f"{targets} link change{'s' if targets != 1 else ''}")
    revisions = sum(map(len, result["notes"].values()))
    if revisions:
        lines.append(f"{revisions} sticky note change{'s' if revisions != 1 else ''}")
    gone, extra = (sum(pair[side] is None for pair in result["pairs"]) for side in (1, 0))
    if gone:
        lines.append(f"{gone} page{'s' if gone != 1 else ''} only in the old file")
    if extra:
        lines.append(f"{extra} page{'s' if extra != 1 else ''} only in the new file")
    return lines


def report(old, new, old_name, new_name, result, progress=lambda done, total: None):
    """A PDF with a summary and each changed page side by side."""
    copies = []
    out = pdf.open()
    try:
        for doc in (old, new):
            copy = pdf.open(stream=doc.tobytes(no_new_id=True), filetype="pdf")
            copies.append(copy)
            copy.bake()     # Comments, stamps and form answers become visible in the report.
        page = out.new_page(width=842, height=595)
        write(page, (40, 34, 800, 74), "Comparison", 26, bold=True)
        write(page, (40, 84, 800, 104), f"Old: {old_name}   ({len(old)} page{'s' if len(old) != 1 else ''})", 12, OLD)
        write(page, (40, 104, 800, 124), f"New: {new_name}   ({len(new)} page{'s' if len(new) != 1 else ''})", 12, NEW)
        lines = summary_lines(result) or ["No differences found."]
        write(page, (40, 146, 420, 290), "\n".join(lines), 14)
        for n, (color, text) in enumerate(((OLD, "Removed or changed, in the old file"), (NEW, "Added or changed, in the new file"), (LOOK, "A picture, line or color looks different"))):
            page.draw_rect((440, 150+n*22, 462, 162+n*22), color=color, fill=color, fill_opacity=.3, width=1)
            write(page, (472, 147+n*22, 800, 167+n*22), text, 11)
        notes = []
        if result["links"]:
            notes.append("Purple outlines show changed links. See Link changes at the end.")
        if result["notes"]:
            notes.append("Blue outlines mark sticky notes. Review their text before sharing this report.")
        if result["same"]:
            notes.append(f"{result['same']} matching page{'s are' if result['same'] != 1 else ' is'} left out.")
        if result["scans"]:
            notes.append("Some pages have no selectable text. Their words were compared only as pictures. For better results, recognize the text first.")
        write(page, (40, 300, 800, 450), "\n".join(notes), 11, (.3, .42, .38))
        toc = [[1, "Summary", 1]]
        for n, (a, b) in enumerate(result["changed"]):
            progress(n, len(result["changed"]))
            page = out.new_page(width=842, height=595)
            toc.append([1, f"Old {a+1 if a is not None else '–'} / New {b+1 if b is not None else '–'}", len(out)])
            for side, number, copy, left, color, name in (("old", a, copies[0], 14, OLD, "Old"), ("new", b, copies[1], 428, NEW, "New")):
                frame = pdf.Rect(left, 34, left+400, 583)
                if number is None:
                    write(page, (left, 12, left+400, 30), f"{name}: no matching page", 11, color, True)
                    page.draw_rect(frame, color=(.8, .85, .83), dashes="[4] 0", width=1)
                    continue
                write(page, (left, 12, left+400, 30), f"{name} page {number+1}", 11, color, True)
                source = copy[number]
                scale = min(frame.width/source.rect.width, frame.height/source.rect.height)
                area = pdf.Rect(left, 34, left+source.rect.width*scale, 34+source.rect.height*scale)
                if source.get_contents():
                    page.show_pdf_page(area, copy, number, rotate=0)
                page.draw_rect(area, color=(.75, .8, .78), width=.6)
                move = pdf.Matrix(scale, 0, 0, scale, area.x0, area.y0)
                for box in join(result["marks"][side].get(number, [])):
                    page.draw_rect(box*move+(-1, -.5, 1, .5), color=color, fill=color, fill_opacity=.25, width=.5)
                for box in result["looks"].get((a, b), []):
                    page.draw_rect((box*move) & area, color=LOOK, fill=LOOK, fill_opacity=.12, width=1)
                for key, ink in (("links", LINK), ("notes", NOTE)):
                    for box, prior, current in result[key].get((a,b), []):
                        if (prior if side == "old" else current) is not None:
                            region = (box*move) & area
                            if not region.is_empty:
                                page.draw_rect(region, color=ink, width=1.5)
        for key, ink, title, description in (
            ("links", LINK, "Link changes", "Targets are shown as text only. Purple outlines mark the link areas."),
            ("notes", NOTE, "Sticky note changes", "Blue outlines mark sticky notes. Review the old and new text before sharing."),
        ):
            entries = [(a,b,box,left,right) for (a,b),changes in result[key].items()
                       for box,left,right in changes]
            y, section = 596, 0
            for i,(a,b,box,left,right) in enumerate(entries,1):
                action = "Added" if left is None else "Removed" if right is None else "Changed"
                label = lambda number: str(number+1) if number is not None else "-"
                heading = (f"{i}. {action}    Old page {label(a)}    New page {label(b)}"
                           f"    Position {box.x0:.1f}, {box.y0:.1f}")
                lines = []
                for caption,value,color in (("Old",left,OLD),("New",right,NEW)):
                    value = "-" if value is None else value or "(empty)"
                    first_line = True
                    for line in value.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
                        for k in range(0,max(1,len(line)),88):
                            lines.append((caption if first_line else "", line[k:k+88], color))
                            first_line = False
                for start in range(0,len(lines),22):
                    chunk = lines[start:start+22]
                    height = 35+19*len(chunk)
                    if y+height > 580:
                        progress(len(result["changed"]),len(result["changed"]))
                        page = out.new_page(width=842, height=595)
                        section += 1
                        toc.append([1, f"{title} {section}",len(out)])
                        write(page, (32,22,810,58), title, 23, ink, True)
                        write(page, (32,60,810,82), description, 11)
                        y = 91
                    write(page, (32,y,810,y+19), heading+(" (continued)" if start else ""), 11, ink, True)
                    for n,(caption,value,color) in enumerate(chunk):
                        at = y+20+n*19
                        if caption:
                            write(page,(32,at,67,at+18),caption,10,color,True)
                        write(page,(71,at,810,at+18),value,10)
                    y += height
                    page.draw_line((32,y-9),(810,y-9),color=(.86,.87,.91))
        out.set_toc(toc)
        return out.tobytes(garbage=3, deflate=True)
    finally:
        out.close()
        for copy in copies:
            copy.close()
