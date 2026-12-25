"""Change pictures that are already part of a page: replace, take out, lift off or save."""
import re

import pymupdf as pdf


def listing(page):
    """Pictures on the page with their displayed box, topmost first."""
    turn, found, seen = page.rotation_matrix, [], {}
    names = {}
    for entry in page.get_images(full=True):
        names.setdefault(entry[0], []).append(entry)
    for info in page.get_image_info(xrefs=True):
        xref = info["xref"]
        nth = seen[xref] = seen.get(xref, -1)+1
        entries = names.get(xref)
        if not xref or not entries:
            continue
        matrix = pdf.Matrix(info["transform"])*pdf.Matrix(turn.a, turn.b, turn.c, turn.d, 0, 0)
        upright = matrix.a > 0 and matrix.d > 0 and abs(matrix.b)+abs(matrix.c) < .01*(matrix.a+matrix.d)
        found.append(dict(xref=xref, nth=nth, entries=entries, upright=upright,
                          box=(pdf.Rect(info["bbox"])*turn).normalize(), size=(info["width"], info["height"])))
    return found[::-1]


def at(page, x, y):
    """The picture under a point. A picture that fills the page is a background or a scan."""
    for item in listing(page):
        whole = (item["box"] & page.rect).get_area() > page.rect.get_area()*.85
        if not whole and item["box"].contains(pdf.Point(x, y)):
            return item
    return None


def image_bytes(doc, item):
    """The picture as (bytes, extension), with its transparency."""
    data = doc.extract_image(item["xref"])
    if not data.get("smask") and data["ext"] in ("jpeg", "png"):
        return data["image"], "jpg" if data["ext"] == "jpeg" else "png"
    pix = pdf.Pixmap(doc, item["xref"])
    if pix.colorspace is None or pix.colorspace.n > 3:
        pix = pdf.Pixmap(pdf.csRGB, pix)
    if data.get("smask"):
        if pix.alpha:
            pix = pdf.Pixmap(pix, 0)
        pix = pdf.Pixmap(pix, pdf.Pixmap(doc, data["smask"]))
    return pix.tobytes("png"), "png"


def swap(page, item, name=None):
    """Point one placement at another picture, or remove it, leaving everything else as it is."""
    doc = page.parent
    entries = item["entries"]
    if any(entry[-1] for entry in entries):
        raise ValueError("This picture is part of a group and can’t be changed on its own.")
    source = page.read_contents()
    # Several names can lead to the same picture.
    keys = b"|".join(re.escape(entry[7].encode()) for entry in entries)
    uses = list(re.finditer(rb"/(?:"+keys+rb")\s+Do(?![\w])", source))
    total = sum(1 for info in page.get_image_info(xrefs=True) if info["xref"] == item["xref"])
    if len(uses) != total:
        raise ValueError("This picture is stored in an unusual way and can’t be changed safely.")
    use = uses[item["nth"]]
    fresh = b"/"+name.encode()+b" Do" if name else b""
    # A new stream, because pages can share the old one.
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, source[:use.start()]+fresh+source[use.end():])
    return xref


def remove(page, item):
    page.set_contents(swap(page, item))


def replace(page, item, data):
    """Put another picture in the same place, whole and unstretched."""
    if not item["upright"]:
        raise ValueError("This picture is turned or mirrored. Rotate the page until it is upright, then try again.")
    pix = pdf.Pixmap(data)
    box = item["box"]
    wanted, shape = box.width/max(box.height, .01), pix.width/pix.height
    if abs(wanted/shape-1) > .01:
        # Clear edges keep the proportions of the new picture.
        if pix.colorspace is None or pix.colorspace.n != 3:
            pix = pdf.Pixmap(pdf.csRGB, pix)
        if not pix.alpha:
            pix = pdf.Pixmap(pix, 1)
        wide, high = (pix.width, round(pix.width/wanted)) if shape > wanted else (round(pix.height*wanted), pix.height)
        canvas = pdf.Pixmap(pdf.csRGB, pdf.IRect(0, 0, wide, high), True)
        canvas.clear_with()
        pix.set_origin((wide-pix.width)//2, (high-pix.height)//2)
        canvas.copy(pix, pix.irect)
        data = canvas.tobytes("png")
    before = {entry[7] for entry in page.get_images(full=True)}
    contents = page.read_contents()
    xref = page.insert_image(pdf.Rect(0, 0, 10, 10), stream=data)
    names = [entry[7] for entry in page.get_images(full=True) if entry[0] == xref]
    name = next((n for n in names if n not in before), names[0])
    clean = page.parent.get_new_xref()
    page.parent.update_object(clean, "<<>>")
    page.parent.update_stream(clean, contents)
    page.set_contents(clean)
    page.set_contents(swap(page, item, name))
