"""Find a signature or stamp in a photo and lift it off the paper.

The light is evened out first, so shadows disappear. Then the mark is separated from the desk,
printed text and lines, and only the mark is returned, cropped and transparent around it.
"""
from collections import Counter
import colorsys

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter

SMALL, CELLS, FULL = 560, 34, 2200
Format, Smooth, Free = QImage.Format, Qt.TransformationMode.SmoothTransformation, Qt.AspectRatioMode.IgnoreAspectRatio


class NotFound(ValueError):
    pass


def scaled(image, side):
    longest = max(image.width(), image.height())
    if longest <= side:
        return image
    return image.scaled(max(1, round(image.width()*side/longest)), max(1, round(image.height()*side/longest)), Free, Smooth)


def channels(image):
    """Red, green and blue as separate byte strings."""
    image = image.convertToFormat(Format.Format_RGBA8888)
    data = bytes(image.constBits())
    return data[0::4], data[1::4], data[2::4]


def opaque(image):
    """Does the picture have no see-through parts?"""
    if not image.hasAlphaChannel():
        return True
    alpha = bytes(scaled(image, SMALL).convertToFormat(Format.Format_RGBA8888).constBits())[3::4]
    return sum(a < 128 for a in alpha) < len(alpha)*.02


def paper(small):
    """Estimate the lit paper behind the ink. Returns (background picture, cells that are paper, columns, rows)."""
    wide, high = small.width(), small.height()
    red, green, blue = channels(small)
    cell = max(3, max(wide, high)//CELLS)
    cols, rows = -(-wide//cell), -(-high//cell)
    tones = {}
    for r in range(rows):
        for c in range(cols):
            inside = [y*wide+x for y in range(r*cell, min(high, (r+1)*cell)) for x in range(c*cell, min(wide, (c+1)*cell))]
            inside.sort(key=lambda i: red[i]+green[i]+blue[i])
            top = inside[int(len(inside)*.75):] or inside
            tones[r, c] = tuple(sum(ch[i] for i in top)/len(top) for ch in (red, green, blue))
    def chroma(t):
        total = max(1, sum(t))
        return t[0]/total, t[1]/total, t[2]/total
    def close(a, b, light):
        x, y = chroma(a), chroma(b)
        return sum(abs(p-q) for p, q in zip(x, y)) < .1 and light < sum(a)/max(1, sum(b)) < 1/light
    # The paper is the largest area whose tone changes only gradually. Bright areas count for more than a dark desk.
    left, areas = set(tones), []
    while left:
        start = left.pop()
        area, waiting = {start}, [start]
        while waiting:
            r, c = waiting.pop()
            for near in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
                if near in left and close(tones[near], tones[r, c], .84):
                    left.remove(near)
                    area.add(near)
                    waiting.append(near)
        areas.append(area)
    best = max(areas, key=lambda a: len(a)*(sum(sum(tones[p]) for p in a)/len(a))**1.5)
    light = sum(sum(tones[p]) for p in best)/len(best)/3
    if light < 70 or len(best) < rows*cols*.08:
        raise NotFound("The paper is too dark. Take the photo in better light.")
    # A filled mark can blend into the paper at its rim. It has another color.
    usual = [sorted(chroma(tones[p])[i] for p in best)[len(best)//2] for i in range(3)]
    best = {p for p in best if sum(abs(v-u) for v, u in zip(chroma(tones[p]), usual)) < .12}
    # Paper on the other side of a line belongs to the sheet too.
    average = tuple(sum(tones[p][i] for p in best)/len(best) for i in range(3))
    for area in areas:
        if not area & best and len(area) > 2 and all(close(tones[p], average, .68) for p in area):
            best |= area
    # Whatever the sheet surrounds is part of it: a filled seal, for example.
    outside, waiting = set(), [(r, c) for r, c in tones if (r in (0, rows-1) or c in (0, cols-1)) and (r, c) not in best]
    outside.update(waiting)
    while waiting:
        r, c = waiting.pop()
        for near in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
            if near in tones and near not in best and near not in outside:
                outside.add(near)
                waiting.append(near)
    known = {p: tones[p] for p in best}
    while len(known) < len(tones):
        ring = {}
        for r, c in tones:
            if (r, c) not in known:
                near = [known[r+i, c+j] for i in (-1, 0, 1) for j in (-1, 0, 1) if (r+i, c+j) in known]
                if near:
                    ring[r, c] = tuple(sum(t[i] for t in near)/len(near) for i in range(3))
        known.update(ring)
    back = QImage(cols, rows, Format.Format_RGB32)
    for (r, c), t in known.items():
        back.setPixelColor(c, r, QColor(*(min(255, max(1, round(v))) for v in t)))
    # Cells at the edge can be cut short, so stretch over their full size and trim.
    return back, set(tones)-outside, cols*cell/wide, rows*cell/high, cell


def flatten(image, back, over_x, over_y):
    """Divide by the paper's light: paper becomes white and shadows vanish."""
    wide, high = image.width(), image.height()
    light = back.scaled(round(wide*over_x), round(high*over_y), Free, Smooth).copy(0, 0, wide, high)
    light.invertPixels()
    result = image.convertToFormat(Format.Format_RGB32)
    p = QPainter(result)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_ColorDodge)
    p.drawImage(0, 0, light)
    p.end()
    return result


def pieces(points):
    """Connected groups of points."""
    left, found = set(points), []
    while left:
        start = left.pop()
        group, waiting = [start], [start]
        while waiting:
            x, y = waiting.pop()
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    near = x+i, y+j
                    if near in left:
                        left.remove(near)
                        group.append(near)
                        waiting.append(near)
        found.append(group)
    return found


def box_of(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs)+1, max(ys)+1


def joined(groups, reach):
    """Combine groups that lie close together."""
    cells = {}
    for n, group in enumerate(groups):
        for x, y in group:
            cells.setdefault((x//reach, y//reach), set()).add(n)
    parent = list(range(len(groups)))
    def root(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n
    for (x, y), members in cells.items():
        first = next(iter(members))
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for other in cells.get((x+i, y+j), ()):
                    parent[root(other)] = root(first)
    result = {}
    for n in range(len(groups)):
        result.setdefault(root(n), []).append(n)
    return list(result.values())


def ruled(points, wide, high):
    """Points on ruled lines or table borders: thin, long, and running to the side of the picture."""
    found = set()
    for turned in (False, True):
        across, down = (high, wide) if turned else (wide, high)
        have = {(y, x) for x, y in points} if turned else set(points)
        rows = {}
        for x, y in have:
            rows.setdefault(y, set()).add(x)
        for y in rows:
            near = sorted(rows[y] | rows.get(y-1, set()) | rows.get(y+1, set()))
            start = last = near[0]
            for x in near[1:]+[10**9]:
                if x-last > 6:
                    if last-start > across*.3 and (start < across*.04 or last > across*.96):
                        for i in rows[y]:
                            if start <= i <= last:
                                up = next(k for k in range(1, 11) if (i, y-k) not in have or k == 10)
                                low = next(k for k in range(1, 11) if (i, y+k) not in have or k == 10)
                                if up+low <= 8:
                                    found.add((y, i) if turned else (i, y))
                    start = x
                last = x
    return found


def solid(points, step=4):
    """How much of the area is filled, not drawn with lines."""
    points = set(points)
    deep = sum(all(q in points for q in ((x-step, y), (x+step, y), (x, y-step), (x, y+step))) for x, y in points)
    return deep/max(1, len(points))


def locate(flat, inside, cell, kind):
    """Points of the mark on the small, evenly lit picture, their box, and whether they are colored ink."""
    # Cells at the end of the sheet show part of the desk.
    whole = inside
    inside = {(r, c) for r, c in inside if all((r+i, c+j) in inside or not (0 <= r+i <= (flat.height()-1)//cell and 0 <= c+j <= (flat.width()-1)//cell)
                                               for i in (-1, 0, 1) for j in (-1, 0, 1))}
    trimmed = len(inside) != len(whole)
    wide, high = flat.width(), flat.height()
    red, green, blue = channels(flat)
    # Printed letters can have thin red and blue edges. Averaged over a few points they are black again.
    soft = channels(flat.scaled(max(1, wide//4), max(1, high//4), Free, Smooth).scaled(wide, high, Free, Smooth))
    ink, vivid, bluish = [], {}, set()
    for i, (r, g, b) in enumerate(zip(red, green, blue)):
        low, top = min(r, g, b), max(r, g, b)
        if low < 205:
            y, x = divmod(i, wide)
            if (y//cell, x//cell) in inside:
                ink.append((x, y))
                around = [ch[i] for ch in soft]
                if top-low > 42 and 18 <= colorsys.rgb_to_hsv(r, g, b)[0]*36 <= 30:
                    bluish.add((x, y))
                if top-low > 42 and max(around)-min(around) > .3*(255-min(around)):
                    vivid[x, y] = round(colorsys.rgb_to_hsv(r, g, b)[0]*36) % 36
    if not ink:
        raise NotFound
    lines = ruled(ink, wide, high)
    ink = [p for p in ink if p not in lines]
    vivid = {p: h for p, h in vivid.items() if p not in lines}
    # Ruled lines seen at an angle break into dashes.
    level, upright = [], []
    for group in pieces(ink):
        a, b, c, d = box_of(group)
        if min(c-a, d-b) <= 11 and max(c-a, d-b) > max(12, 6*min(c-a, d-b)):
            (level if c-a > d-b else upright).append(group)
    dashes = [g for part in (level, upright) if len(part) > 3 for g in part]
    if dashes:
        gone = {p for group in dashes for p in group}
        ink = [p for p in ink if p not in gone]
        vivid = {p: h for p, h in vivid.items() if p not in gone}
    chosen, colored = ink, None
    area = wide*high
    if kind == "stamp" and len(vivid) > max(.12*len(ink), area*.0015):
        # Stamp ink has one color. Black print, a table and pen strokes around it do not.
        count = Counter(vivid.values())
        hue = max(range(36), key=lambda h: sum(count[(h+k) % 36] for k in (-2, -1, 0, 1, 2)))
        same = [p for p, h in vivid.items() if min((h-hue) % 36, (hue-h) % 36) <= 3]
        if len(same) > area*.001:
            taken = set(same)
            others = [p for p in vivid if p not in taken]
            colored = len(others) < len(same)*.15 or solid(others) < .15
            # A printed seal can have several filled colors. A pen stroke across a stamp is not filled.
            chosen = same if colored else ink
    elif kind == "signature":
        pen = [p for p, h in vivid.items() if 18 <= h <= 29]
        if len(pen) > max(area*.0006, .012*len(ink)):
            # Where the pen crosses a stamp the average is mixed. Take the blue points beside sure ones too.
            sure = {(x//4, y//4) for x, y in pen}
            taken = set(pen) | {(x, y) for x, y in bluish-lines if any((x//4+i, y//4+j) in sure for i in (-1, 0, 1) for j in (-1, 0, 1))}
            pen = list(taken)
            chosen, colored = pen, True
            rest = [p for p in ink if p not in taken]
            tone = lambda part: sorted(min(ch[y*wide+x] for ch in (red, green, blue)) for x, y in part)[len(part)*3//10]
            if len(rest) > area*.0004 and tone(pen) > 125 and tone(pen)-tone(rest) > 50:
                chosen, colored = rest, None        # Pale ruled lines behind a black pen.
    groups = pieces(chosen)
    # What is left of a pale line is thin, and much lighter than the mark.
    dark = [min(red[y*wide+x], green[y*wide+x], blue[y*wide+x]) for x, y in chosen]
    pale = sorted(dark)[len(dark)*3//10]+55 if dark else 255
    def remnant(group):
        a, b, c, d = box_of(group)
        return min(c-a, d-b) <= 4 and min(min(red[y*wide+x], green[y*wide+x], blue[y*wide+x]) for x, y in group) > pale
    groups = [g for g in groups if not remnant(g)]
    total = sum(map(len, groups))
    kept = []
    for group in groups:
        a, b, c, d = box_of(group)
        w, h = c-a, d-b
        edge = a <= 1 or b <= 1 or c >= wide-1 or d >= high-1 or trimmed and any(
            (y//cell+i, x//cell+j) not in inside for x, y in group for i, j in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)))
        line = (h <= max(4, high*.012) and w > wide*.3) or (w <= max(4, wide*.012) and h > high*.3)
        if (edge and len(group) < total*.5 and (w > wide*.12 or h > high*.12 or len(group) < 12)) or line:
            continue        # The end of the sheet, a shadow, or a ruled line.
        if len(group) > 2:
            kept.append(group)
    if not kept:
        raise NotFound
    small = []
    if kind == "signature" and not colored and len(kept) > 40:
        # Printed letters share one size. Handwriting is larger.
        heights = sorted(box_of(g)[3]-box_of(g)[1] for g in kept)
        usual = heights[len(heights)//2]
        large = [g for g in kept if box_of(g)[3]-box_of(g)[1] > usual*1.8+1]
        if large:
            small = [g for g in kept if g not in large]
            kept = large
    boxes = [box_of(g) for g in kept]
    clusters = joined(kept, max(4, round(max(wide, high)*(.03 if kind == "stamp" else .022))))
    def bounds(cluster):
        part = [boxes[n] for n in cluster]
        return min(p[0] for p in part), min(p[1] for p in part), max(p[2] for p in part), max(p[3] for p in part)
    def score(cluster):
        # Long joined strokes, not many small letters. Marks near the middle win a close call.
        a, b, c, d = bounds(cluster)
        sizes = [(boxes[n][2]-boxes[n][0], boxes[n][3]-boxes[n][1]) for n in cluster]
        size = sum(sorted((min(w, 3*h)*h for w, h in sizes), reverse=True)[:6])
        off = abs((a+c)/2/wide-.5)+abs((b+d)/2/high-.5)
        if kind == "stamp":
            size = sum(len(kept[n]) for n in cluster)*min(c-a, d-b)
        return size*(1.2-.5*off)
    best = max(clusters, key=score)
    a, b, c, d = bounds(best)
    extra = []
    changed = True
    while changed:
        changed = False
        for cluster in clusters:
            if not set(cluster)-set(best):
                continue
            e, f, g, h = bounds(cluster)
            within = e >= a-2 and f >= b-2 and g <= c+2 and h <= d+2
            beside = False
            if kind == "signature":
                # First and last name, or a dot, written a little apart.
                overlap = min(d, h)-max(b, f) > .45*min(d-b, h-f)
                gap = max(e-c, a-g, 0)
                beside = overlap and gap < .45*(d-b)+wide*.03 and (h-f) > .4*(d-b)
            if within or beside:
                best = best+[n for n in cluster if n not in best]
                a, b, c, d = min(a, e), min(b, f), max(c, g), max(d, h)
                changed = True
        for group in list(small):
            # Low letters of the same signature.
            e, f, g, h = box_of(group)
            if h-f > usual*1.15 and b-2 <= (f+h)/2 <= d+2 and max(e-c, a-g, 0) < (d-b)*.6:
                a, b, c, d = min(a, e), min(b, f), max(c, g), max(d, h)
                extra += group
                small.remove(group)
                changed = True
    points = [p for n in best for p in kept[n]]+extra
    points += [p for g in small if a <= box_of(g)[0] and b <= box_of(g)[1] and c >= box_of(g)[2] and d >= box_of(g)[3] for p in g]
    if colored:
        # The ink's own color: how much of each part of white light it takes away.
        middle = lambda values: sorted(values)[len(values)//2]
        taken = [middle([255-ch[y*wide+x] for x, y in points]) for ch in (red, green, blue)]
        colored = tuple(v/max(1, *taken) for v in taken)
        like = likeness(colored)
        if sum(like(red[y*wide+x], green[y*wide+x], blue[y*wide+x]) > .6 for x, y in points) < len(points)*.8:
            colored = None        # A seal in several colors.
    if max(c-a, d-b) < 8:
        raise NotFound
    return points, (a, b, c, d), colored


def likeness(ink):
    """A measure of how much a color looks like this ink: about 1 for the ink, 0 for black."""
    p, q, t = (v-1 for v in ink)
    size = max(.01, p*p+q*q+t*t)
    def like(r, g, b):
        top = max(1, 255-min(r, g, b))
        return (((255-r)/top-1)*p+((255-g)/top-1)*q+((255-b)/top-1)*t)/size
    return like


def lift(flat, mask=None, colored=None, strict=False):
    """Turn white paper transparent. On white paper the result looks exactly like the photo."""
    wide, high = flat.width(), flat.height()
    red, green, blue = channels(flat)
    ramp = bytes(0 if v > 228 else min(255, round((228-v)*255/112)) for v in range(256))
    alpha = bytes(map(min, red, green, blue)).translate(ramp)
    if mask is not None:
        cover = channels(mask)[0]
        alpha = bytes(a if m > 200 else a*m//200 for a, m in zip(alpha, cover))
    if colored:
        # Keep this ink only. Black takes away all light equally, and other inks differ in their own way.
        like_ink = likeness(colored)
        # Black letters have thin colored edges. Averaged with the letter they are black.
        soft = channels(flat.scaled(max(1, wide//6), max(1, high//6), Free, Smooth).scaled(wide, high, Free, Smooth))
        def tint(a, r, g, b, i, j, k):
            if not a or strict and like_ink(i, j, k) < .3:
                return 0
            like = like_ink(r, g, b)
            return a if like > .62 else 0 if like < .4 else round(a*(like-.4)/.22)
        alpha = bytes(map(tint, alpha, red, green, blue, *soft))
    data = bytearray(wide*high*4)
    for n, channel in enumerate((red, green, blue)):
        data[n::4] = bytes(min(a, max(0, v+a-255)) for v, a in zip(channel, alpha))
    data[3::4] = alpha
    return QImage(bytes(data), wide, high, wide*4, Format.Format_RGBA8888_Premultiplied).convertToFormat(Format.Format_ARGB32)


def trim(image, border=3):
    """Crop a transparent picture to what can be seen."""
    small = scaled(image, SMALL).convertToFormat(Format.Format_RGBA8888)
    alpha = bytes(small.constBits())[3::4]
    points = [(i % small.width(), i//small.width()) for i, a in enumerate(alpha) if a > 40]
    if not points:
        raise NotFound
    a, b, c, d = box_of(points)
    zoom = image.width()/small.width()
    return QRect(int(a*zoom)-border, int(b*zoom)-border, int((c-a)*zoom)+2*border+1, int((d-b)*zoom)+2*border+1).intersected(image.rect())


def cut(image, kind="signature", area=None):
    """Return (transparent mark, where it was in the picture). kind is signature, stamp or whole."""
    if image.isNull():
        raise ValueError("This picture could not be read.")
    if not opaque(image):
        box = trim(image) if area is None else area.intersected(image.rect())
        return image.copy(box), box
    chosen = (area or image.rect()).intersected(image.rect())
    if chosen.width() < 12 or chosen.height() < 12:
        raise ValueError("Choose a larger area.")
    source = image.copy(chosen).convertToFormat(Format.Format_RGB32)
    small = scaled(source, SMALL)
    back, inside, over_x, over_y, cell = paper(small)
    zoom = source.width()/small.width()
    if kind == "whole":
        work = scaled(source, FULL)
        return lift(flatten(work, back, over_x, over_y)), chosen
    try:
        points, (a, b, c, d), colored = locate(flatten(small, back, over_x, over_y), inside, cell, kind)
    except NotFound:
        raise NotFound(f"No {kind} was found in this picture. Drag a box around it.") from None
    # A soft mask keeps nearby print and lines out.
    cover = QImage(small.width(), small.height(), Format.Format_RGB32)
    cover.fill(0)
    grow = 3
    p = QPainter(cover)
    for x, y in points:
        p.fillRect(x-grow, y-grow, 2*grow+1, 2*grow+1, Qt.GlobalColor.white)
    p.end()
    edge = grow+1
    box = QRect(int((a-edge)*zoom), int((b-edge)*zoom), int((c-a+2*edge)*zoom)+1, int((d-b+2*edge)*zoom)+1).intersected(source.rect())
    # Only the needed part is worked on in full detail.
    light = back.scaled(round(source.width()*over_x), round(source.height()*over_y), Free, Smooth).copy(box)
    part = scaled(source.copy(box), 1200)
    flat = flatten(part, light, 1, 1)
    mask = cover.scaled(source.size(), Free, Smooth).copy(box).scaled(part.size(), Free, Smooth)
    # A pen stroke is thin, so averaging it with a stamp it crosses would break it.
    mark = lift(flat, mask, colored, kind == "stamp")
    # The extraction mask already includes a soft edge around the ink.
    exact = trim(mark, border=2)
    ratio = box.width()/part.width()
    place = QRect(chosen.x()+box.x()+round(exact.x()*ratio), chosen.y()+box.y()+round(exact.y()*ratio), round(exact.width()*ratio), round(exact.height()*ratio))
    return mark.copy(exact), place
