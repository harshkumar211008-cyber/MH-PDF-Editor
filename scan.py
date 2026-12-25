"""Turn phone photos of paper into straight, clean PDF pages.

The sheet's four edges are found in a small copy of the photo. The sheet is then pulled straight,
and the light is evened out so that the paper is white and shadows disappear.
"""
from math import hypot, log

import pymupdf as pdf
from PySide6.QtCore import QBuffer, QIODevice, QPointF, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter, QPolygonF, QTransform

import cutout
import photos

LOOKS = ("Clean color", "Clean gray", "Black and white", "Original color")
LAYOUTS = ("Automatic", "A4", "Letter", "ID card, front and back")
SMALL, LONG = 260, 2600
A4, LETTER, CARD = (595, 842), (612, 792), (85.6/25.4*72, 54/25.4*72)
WHOLE = [(0, 0), (1, 0), (1, 1), (0, 1)]
Format = QImage.Format


def load(path, side=None):
    if photos.is_heic(path):
        image = photos.read_heic(path)
        return cutout.scaled(image, side) if side else image
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if side and max(size.width(), size.height()) > side*2:
        reader.setScaledSize(size.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio))       # Much faster for JPEG.
    image = reader.read()
    if image.isNull():
        raise ValueError(f"This photo could not be read: {path}")
    if image.hasAlphaChannel():
        flat = QImage(image.size(), Format.Format_RGB32)
        flat.fill(Qt.GlobalColor.white)
        p = QPainter(flat)
        p.drawImage(0, 0, image)
        p.end()
        image = flat
    return cutout.scaled(image, side) if side else image


# Finding the sheet

def split_value(values):
    """The value that best divides the numbers 0-255 into two groups (Otsu)."""
    counts = [0]*256
    for v in values:
        counts[v] += 1
    total, whole = len(values), sum(i*n for i, n in enumerate(counts))
    best, at, below, part = -1, 128, 0, 0
    for i, n in enumerate(counts):
        below += n
        part += i*n
        if below and below < total:
            gap = below*(total-below)*(part/below-(whole-part)/(total-below))**2
            if gap > best:
                best, at = gap, i
    return at


def largest(mask, wide, high):
    """The largest connected area of a mask, with its holes filled."""
    seen, best = bytearray(mask), []
    for start in range(len(mask)):
        if not seen[start]:
            continue
        seen[start], area, at = 0, [start], 0
        while at < len(area):
            i = area[at]
            at += 1
            x = i % wide
            for near, fits in ((i-1, x), (i+1, x < wide-1), (i-wide, i >= wide), (i+wide, i < wide*(high-1))):
                if fits and seen[near]:
                    seen[near] = 0
                    area.append(near)
        if len(area) > len(best):
            best = area
    rest = bytearray(b"\1")*len(mask)
    for i in best:
        rest[i] = 0
    waiting = [i for i in range(len(mask)) if rest[i] and (i % wide in (0, wide-1) or i < wide or i >= wide*(high-1))]
    for i in waiting:
        rest[i] = 0
    outside = set(waiting)
    while waiting:
        i = waiting.pop()
        x = i % wide
        for near, fits in ((i-1, x), (i+1, x < wide-1), (i-wide, i >= wide), (i+wide, i < wide*(high-1))):
            if fits and rest[near]:
                rest[near] = 0
                outside.add(near)
                waiting.append(near)
    return bytearray(i not in outside for i in range(len(mask)))


def opened(mask, wide, high):
    """Cut thin bridges, such as a bright line on the desk that touches the sheet."""
    for keep in (min, max):
        rows = [mask[r*wide:(r+1)*wide] for r in range(high)]
        for _ in range(2):
            rows = [bytearray(map(keep, row, b"\0"+row[:-1] if keep is max else row[:1]+row[:-1], row[1:]+(b"\0" if keep is max else row[-1:]))) for row in rows]
            rows = [bytearray(map(keep, rows[max(0, r-1)], rows[r], rows[min(high-1, r+1)])) for r in range(high)]
        mask = bytearray().join(rows)
    return mask


def hull(points):
    points = sorted(set(points))
    def half(some):
        line = []
        for p in some:
            while len(line) > 1 and (line[-1][0]-line[-2][0])*(p[1]-line[-2][1])-(line[-1][1]-line[-2][1])*(p[0]-line[-2][0]) <= 0:
                line.pop()
            line.append(p)
        return line[:-1]
    return half(points)+half(points[::-1])


def cross(a, b, c, d):
    """Where the lines a-b and c-d meet, or None."""
    p, q, r, s = b[0]-a[0], b[1]-a[1], d[0]-c[0], d[1]-c[1]
    under = p*s-q*r
    if abs(under) < 1e-9:
        return None
    t = ((c[0]-a[0])*s-(c[1]-a[1])*r)/under
    return a[0]+t*p, a[1]+t*q


def area_of(points):
    return abs(sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(points, points[1:]+points[:1])))/2


def four(points):
    """The four-sided shape that fits most closely around a rounded one."""
    points = list(points)
    while len(points) > 4:
        best = None
        for i in range(len(points)):
            a, b, c, d = (points[(i+k) % len(points)] for k in range(4))
            corner = cross(a, b, c, d)
            if corner and (corner[0]-b[0])*(b[0]-a[0])+(corner[1]-b[1])*(b[1]-a[1]) >= 0:
                extra = area_of([b, corner, c])
                if best is None or extra < best[0]:
                    best = extra, i, corner
        if not best:
            return None
        _, i, corner = best
        n = len(points)
        drop = {(i+1) % n, (i+2) % n}
        points = [corner if k == (i+1) % n else p for k, p in enumerate(points) if k not in drop or k == (i+1) % n]
    return points if len(points) == 4 else None


def straighten(points, edge):
    """Lay each side along the edge points near it, which gives corners finer than one pixel."""
    lines = []
    for a, b in zip(points, points[1:]+points[:1]):
        long = hypot(b[0]-a[0], b[1]-a[1])
        if long < 8:
            return points
        ux, uy = (b[0]-a[0])/long, (b[1]-a[1])/long
        near = [(x, y) for x, y in edge if .1*long < (x-a[0])*ux+(y-a[1])*uy < .9*long and abs((x-a[0])*uy-(y-a[1])*ux) < 3.5]
        if len(near) < 8:
            lines.append((a, b))
            continue
        mx, my = sum(p[0] for p in near)/len(near), sum(p[1] for p in near)/len(near)
        off = [(y-my)*ux-(x-mx)*uy for x, y in near]
        along = [(x-mx)*ux+(y-my)*uy for x, y in near]
        tilt = sum(o*t for o, t in zip(off, along))/max(1e-9, sum(t*t for t in along))
        lines.append(((mx, my), (mx+ux-uy*tilt, my+uy+ux*tilt)))
    result = [cross(*lines[i-1], *lines[i]) for i in range(4)]
    if None in result or any(hypot(p[0]-q[0], p[1]-q[1]) > 12 for p, q in zip(result, points)):
        return points
    return result


def masks(small):
    wide, high = small.width(), small.height()
    red, green, blue = cutout.channels(small)
    light = bytes((r*3+g*6+b) // 10 for r, g, b in zip(red, green, blue))
    at = split_value(light)
    yield bytearray(v > at for v in light)
    # Something that differs from the table around it, whatever its color. The table can be lit from one side.
    rim = [i for i in range(wide*high) if min(i % wide, wide-1-i % wide) < 5 or min(i//wide, high-1-i//wide) < 5]
    away = [0]*(wide*high)
    for channel in (red, green, blue):
        logs = [log(v+8) for v in range(256)]
        across, down, base = slope([(i % wide, i//wide, logs[channel[i]]) for i in rim])
        for i, v in enumerate(channel):
            away[i] += abs(logs[v]-base-across*(i % wide)-down*(i//wide))
    away = bytes(min(255, round(v*110)) for v in away)
    at = split_value(away)
    # Just above the table's own pattern, for a pale card on a pale table.
    calm = sorted(away[i] for i in rim)[len(rim)*9//10]+5
    for level in sorted({at, at*2//3, at//3, calm}, reverse=True):
        if level > 4:
            yield bytearray(v > level for v in away)


def slope(points):
    """The plane that lies closest to most of the points (x, y, value): (change across, change down, value at 0, 0)."""
    for _ in range(3):
        n = len(points)
        mx, my, mv = (sum(p[k] for p in points)/n for k in range(3))
        xx = sum((p[0]-mx)**2 for p in points) or 1
        yy = sum((p[1]-my)**2 for p in points) or 1
        xy = sum((p[0]-mx)*(p[1]-my) for p in points)
        xv = sum((p[0]-mx)*(p[2]-mv) for p in points)
        yv = sum((p[1]-my)*(p[2]-mv) for p in points)
        under = xx*yy-xy*xy or 1
        a, b = (xv*yy-yv*xy)/under, (yv*xx-xv*xy)/under
        c = mv-a*mx-b*my
        # Leave out what isn't table, such as a corner of the sheet, and look again.
        points = sorted(points, key=lambda p: abs(p[2]-a*p[0]-b*p[1]-c))[:max(20, n*8//10)]
    return a, b, c


def has_edges(small, points):
    """Is there a visible step along every side? A shadow has none."""
    wide, high = small.width(), small.height()
    layers = cutout.channels(small)
    middle = sum(p[0] for p in points)/4, sum(p[1] for p in points)/4
    def tone(x, y):
        spots = [min(high-1, max(0, round(y)+j))*wide+min(wide-1, max(0, round(x)+i)) for i in (-1, 0, 1) for j in (-1, 0, 1)]
        return [sum(layer[i] for i in spots)/9 for layer in layers]
    for a, b in zip(points, points[1:]+points[:1]):
        long = hypot(b[0]-a[0], b[1]-a[1])
        nx, ny = (b[1]-a[1])/long, (a[0]-b[0])/long
        if (middle[0]-a[0])*nx+(middle[1]-a[1])*ny > 0:
            nx, ny = -nx, -ny
        clear = asked = 0
        for step in range(1, 20):
            x, y = a[0]+(b[0]-a[0])*step/20, a[1]+(b[1]-a[1])*step/20
            if not (3 < x+3*nx < wide-3 and 3 < y+3*ny < high-3):
                continue        # The sheet runs to the end of the photo here.
            asked += 1
            clear += sum(abs(p-q) for p, q in zip(tone(x+3*nx, y+3*ny), tone(x-3*nx, y-3*ny))) > 12
        if clear < asked*.7:
            return False
    return True


def snapped(image, points):
    """Move each side onto the strongest edge close to it, in a finer copy of the photo."""
    fine = cutout.scaled(image, 1000)
    wide, high = fine.width(), fine.height()
    layers = cutout.channels(fine)
    def tone(x, y):
        i = min(high-1, max(0, int(y)))*wide+min(wide-1, max(0, int(x)))
        return [layer[i] for layer in layers]
    p = [(x*wide, y*high) for x, y in points]
    lines = []
    for a, b in zip(p, p[1:]+p[:1]):
        long = hypot(b[0]-a[0], b[1]-a[1])
        ux, uy = (b[0]-a[0])/long, (b[1]-a[1])/long
        found = []
        for step in range(3, 38):
            t = long*step/40
            x, y = a[0]+ux*t, a[1]+uy*t
            if not (14 < x < wide-14 and 14 < y < high-14):
                continue
            row = [tone(x-uy*k, y+ux*k) for k in range(-13, 14)]
            steps = [sum(abs(q+r-v-w) for q, r, v, w in zip(row[n-1], row[n-2], row[n+1], row[n+2])) for n in range(2, 25)]
            # A nearby edge counts for more than a stripe farther away on the table.
            at = max(range(23), key=lambda n: steps[n]*(1-.05*abs(n-11)))
            jump = steps[at]
            if jump > 30:
                found.append((t, 0, at-11+.5))
        if len(found) < 12:
            lines.append((a, b))
            continue
        tilt, _, base = slope(found)
        # If the edges found don't lie on one line, the first estimate is safer.
        if sorted(abs(off-base-tilt*t) for t, _, off in found)[len(found)*6//10] > 1.6:
            lines.append((a, b))
            continue
        lines.append(tuple((a[0]+ux*t-uy*(base+tilt*t), a[1]+uy*t+ux*(base+tilt*t)) for t in (0, long)))
    result = [cross(*lines[i-1], *lines[i]) for i in range(4)]
    if None in result or any(hypot(q[0]-r[0], q[1]-r[1]) > 22 for q, r in zip(result, p)):
        return points
    return [(x/wide, y/high) for x, y in result]


def corners(image):
    """The sheet's corners as parts of the width and height: top left, top right, bottom right, bottom left. None if unsure."""
    small = cutout.scaled(image, SMALL)
    wide, high = small.width(), small.height()
    best = None
    for mask in masks(small):
        shape = largest(opened(mask, wide, high), wide, high)
        filled = sum(shape)
        if not .1*wide*high < filled < .985*wide*high:
            continue
        # Edge points sit on the outer rim of the pixels.
        edge = []
        for y in range(high):
            row = shape[y*wide:(y+1)*wide]
            if any(row):
                edge += [(row.index(1), y+.5), (row.rindex(1)+1, y+.5)]
        for x in range(wide):
            line = shape[x::wide]
            if any(line):
                edge += [(x+.5, line.index(1)), (x+.5, line.rindex(1)+1)]
        found = four(hull(edge))
        if not found:
            continue
        found = straighten(found, edge)
        size = area_of(found)
        sides = [hypot(a[0]-b[0], a[1]-b[1]) for a, b in zip(found, found[1:]+found[:1])]
        alike = min(filled, size)/max(filled, size)
        if alike < .9 or min(sides) < .12*max(sides) or min(sides[0], sides[2]) < .45*max(sides[0], sides[2]) or min(sides[1], sides[3]) < .45*max(sides[1], sides[3]):
            continue
        if not has_edges(small, found):
            continue
        score = alike**6*(size/(wide*high))**.4
        if best is None or score > best[0]:
            best = score, found
            if alike > .98 and size > .25*wide*high:
                break       # Clear enough.
    if not best:
        return None
    # Start at the top left and go around clockwise.
    points = best[1]
    if sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(points, points[1:]+points[:1])) < 0:
        points = points[::-1]
    first = min(range(4), key=lambda i: points[i][0]+points[i][1])
    points = points[first:]+points[:first]
    points = [(x*small.width(), y*small.height()) for x, y in snapped(image, [(x/wide, y/high) for x, y in points])]
    # A hair inside the edge, so no rim of the table is left.
    x0, y0 = sum(p[0] for p in points)/4, sum(p[1] for p in points)/4
    points = [(x0+(x-x0)*.995, y0+(y-y0)*.995) for x, y in points]
    return [(min(1, max(0, x/wide)), min(1, max(0, y/high))) for x, y in points]


# Making the page

def turned(points, quarter):
    """The corners after turning the page clockwise."""
    quarter %= 4
    return points[-quarter:]+points[:-quarter] if quarter else list(points)


def shape_of(points, width, height):
    """Width and height of the sheet in photo pixels, corrected for the tilt of the camera."""
    p = [(x*width, y*height) for x, y in points]
    side = lambda a, b: hypot(p[a][0]-p[b][0], p[a][1]-p[b][1])
    wide, high = max(side(0, 1), side(3, 2), 2), max(side(0, 3), side(1, 2), 2)
    # A tilted sheet looks shorter. Its true proportions follow from how its sides run together (Zhang and He, 2006).
    a, b, d, c = ((x-width/2, y-height/2, 1) for x, y in p)
    over = lambda m, n: (m[1]*n[2]-m[2]*n[1], m[2]*n[0]-m[0]*n[2], m[0]*n[1]-m[1]*n[0])
    dot = lambda m, n: sum(x*y for x, y in zip(m, n))
    try:
        k, m = dot(over(a, d), c)/dot(over(b, d), c), dot(over(a, d), b)/dot(over(c, d), b)
        across, down = [[t*q-r for q, r in zip(far, a)] for t, far in ((k, b), (m, c))]
        lens, long = .74*max(width, height), max(width, height)
        if abs(across[2]*down[2]) > 1e-4:
            square = -(across[0]*down[0]+across[1]*down[1])/(across[2]*down[2])
            if (.55*long)**2 < square < (1.6*long)**2:
                lens = square**.5
        size = lambda v: ((v[0]/lens)**2+(v[1]/lens)**2+v[2]**2)**.5
        ratio = size(down)/size(across)
    except ZeroDivisionError:
        return wide, high
    if not .5 < ratio/(high/wide) < 2:
        return wide, high
    return (wide, wide*ratio) if wide*ratio >= high else (high/ratio, high)


def usable(points):
    """Do the corners form a shape that can be pulled straight?"""
    turns = [(b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]) for a, b, c in zip(points, points[1:]+points[:1], points[2:]+points[:2])]
    return min(turns) > .0004


def pull(image, points, width, height):
    """The sheet as a straight picture of the given size."""
    source = QPolygonF([QPointF(x*image.width(), y*image.height()) for x, y in points])
    target = QPolygonF([QPointF(0, 0), QPointF(width, 0), QPointF(width, height), QPointF(0, height)])
    change = QTransform.quadToQuad(source, target)
    if not isinstance(change, QTransform) or not usable(points):
        raise ValueError("These corners don’t form a page. Move them to the corners of the paper.")
    result = QImage(width, height, Format.Format_RGB32)
    result.fill(Qt.GlobalColor.white)
    p = QPainter(result)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setTransform(change)
    p.drawImage(0, 0, image)
    p.end()
    return result


def light_of(image):
    """The paper's light across the page: what each spot would look like without ink."""
    small = cutout.scaled(image, 90)
    wide, high = small.width(), small.height()
    reach = max(3, max(wide, high)//14)
    layers = []
    for channel in cutout.channels(small):
        white = sorted(channel)[int(len(channel)*.95)]
        rows = [channel[r*wide:(r+1)*wide] for r in range(high)]
        for pick in (max, min):         # The brightest nearby spot, then back, so edges of shadows stay in place.
            rows = [[pick(row[max(0, c-reach):c+reach+1]) for c in range(wide)] for row in rows]
            rows = list(map(list, zip(*[[pick(col[max(0, r-reach):r+reach+1]) for r in range(high)] for col in zip(*rows)])))
        # Large dark pictures are part of the page, not a shadow.
        layers.append([max(v, round(white*.5), 1) for row in rows for v in row])
    data = bytearray(4*wide*high)
    data[0::4], data[1::4], data[2::4], data[3::4] = (*(bytes(layer) for layer in layers), b"\xff"*(wide*high))
    return QImage(bytes(data), wide, high, 4*wide, Format.Format_RGBA8888).convertToFormat(Format.Format_RGB32)


def curve(low, high):
    return bytes(min(255, max(0, round((v-low)*255/(high-low)))) for v in range(256))


def finish(image, look):
    """Apply one of LOOKS."""
    if look == LOOKS[3]:
        return image
    image = cutout.flatten(image, light_of(image), 1, 1)
    kind = Format.Format_RGB888 if look == LOOKS[0] else Format.Format_Grayscale8
    image = image.convertToFormat(kind)
    sample = sorted(bytes(cutout.scaled(image, 300).convertToFormat(Format.Format_Grayscale8).constBits()))
    dark = min(110, sample[len(sample)//200])
    if look == LOOKS[2]:
        edge = min(200, max(120, round(dark+(255-dark)*.62)))
        table = bytes(255 if v > edge else 0 for v in range(256))
    else:
        table = curve(dark*.75, 232)
    data = bytes(image.constBits()).translate(table)
    result = QImage(data, image.width(), image.height(), image.bytesPerLine(), kind).copy()
    if look == LOOKS[2]:
        result = result.convertToFormat(Format.Format_Mono, Qt.ImageConversionFlag.ThresholdDither)
        if result.color(0) != 0xff000000:       # Black first, so that it is stored with one bit for each dot.
            result.invertPixels()
            result.setColorTable([0xff000000, 0xffffffff])
    return result


def straight(image, points, look, long=LONG, ratio=None):
    """One finished sheet. ratio is height / width, when the real paper size is known."""
    wide, high = shape_of(points, image.width(), image.height())
    if ratio:
        wide, high = (wide, wide*ratio) if wide*ratio >= high else (high/ratio, high)
    zoom = min(1, long/max(wide, high))
    return finish(pull(image, points, max(2, round(wide*zoom)), max(2, round(high*zoom))), look)


def paper_for(points, width, height, layout):
    """((page width, page height), real height / width of the sheet or None to keep the photo's)"""
    wide, high = shape_of(points, width, height)
    ratio = high/wide
    if layout == LAYOUTS[3]:
        w, h = CARD if ratio < 1 else CARD[::-1]
        return A4, h/w
    paper = LETTER if layout == "Letter" else A4
    paper = paper if ratio >= 1 else paper[::-1]
    real = paper[1]/paper[0]
    # A tilted photo squeezes the sheet a little, so nearly the right shape is the right shape.
    if .84 < ratio/real < 1.19:
        return paper, real
    if layout == LAYOUTS[0]:
        return ((595, 595*ratio) if ratio >= 1 else (842, max(72, 842*ratio))), None
    return paper, None


def place_for(n, paper, ratio, wide, high, layout):
    """Where picture number n goes on its paper."""
    if layout == LAYOUTS[3]:
        w, h = CARD if wide >= high else CARD[::-1]
        top = 430 if n % 2 else 400-h
        return pdf.Rect((paper[0]-w)/2, top, (paper[0]+w)/2, top+h)
    if ratio or layout == LAYOUTS[0]:
        return pdf.Rect(0, 0, *paper)
    zoom = min((paper[0]-56)/wide, (paper[1]-56)/high)
    return pdf.Rect((paper[0]-wide*zoom)/2, (paper[1]-high*zoom)/2, (paper[0]+wide*zoom)/2, (paper[1]+high*zoom)/2)


def encoded(image):
    store = QBuffer()
    store.open(QIODevice.OpenModeFlag.WriteOnly)
    plain = image.format() == Format.Format_Mono
    if not image.save(store, "PNG" if plain else "JPEG", -1 if plain else 84):
        raise ValueError("The picture could not be saved.")
    return bytes(store.data())


def one_bit(doc, xref, picture):
    """Store a black and white picture with one bit for each dot, which takes much less room."""
    data, row, line = bytes(picture.constBits()), picture.bytesPerLine(), (picture.width()+7)//8
    doc.update_object(xref, f"<</Type/XObject/Subtype/Image/Width {picture.width()}/Height {picture.height()}/BitsPerComponent 1/ColorSpace/DeviceGray>>")
    doc.update_stream(xref, b"".join(data[n:n+line] for n in range(0, len(data), row)), new=True)


def build(sheets, look, layout, tick=None):
    """A PDF from [(path, corners)]."""
    result = pdf.open()
    cards = layout == LAYOUTS[3]
    try:
        for n, (path, points) in enumerate(sheets):
            image = load(path)
            paper, ratio = paper_for(points, image.width(), image.height(), layout)
            picture = straight(image, points, look, 1300 if cards else LONG, ratio)
            if not cards or n % 2 == 0:
                result.new_page(width=paper[0], height=paper[1])
            size = place_for(n, paper, ratio, picture.width(), picture.height(), layout)
            xref = result[-1].insert_image(size, stream=encoded(picture), keep_proportion=True)
            if picture.format() == Format.Format_Mono:
                one_bit(result, xref, picture)
            if tick:
                tick(n+1, len(sheets))
        return result
    except BaseException:
        result.close()
        raise
