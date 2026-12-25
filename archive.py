"""Save a copy for long-term storage: PDF/A-2b (ISO 19005-2, level B).

Every page is drawn again into a new file, so fonts and colors are stored inside it and nothing
in it can change. Each new page is compared with the original. A page that would look different
is stored as a picture, with its words kept for searching.
"""
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import re

import pymupdf as pdf

import lettering
import joined
import screenfont

STEP = 20


def profile():
    from PySide6.QtGui import QColorSpace
    return bytes(QColorSpace(QColorSpace.NamedColorSpace.SRgb).iccProfile())


def text_cells(a, b):
    """The 2-point squares under letters that stand in the same place on both pages, or None if some don't."""
    one, two = a.get_texttrace(), b.get_texttrace()
    before, after = ([c for span in trace for c in span["chars"] if c[1] >= 0] for trace in (one, two))
    if len(before) != len(after):
        return None
    m = a.rotation_matrix
    for (_, glyph, (x, y), _), (_, other, (u, v), _) in zip(before, after):
        if glyph != other or abs(x*m.a+y*m.c+m.e-u) > 1 or abs(x*m.b+y*m.d+m.f-v) > 1:
            return None
    cells = set()
    for span in one:
        straight = min(abs(span["dir"][0]), abs(span["dir"][1])) < .001
        for box in [span["bbox"]] if straight else [c[3] for c in span["chars"]]:
            box = (pdf.Rect(box)*m).normalize()
            cells.update((x, y) for x in range(int(box.x0/2)-1, int(box.x1/2)+2) for y in range(int(box.y0/2)-1, int(box.y1/2)+2))
    return cells


def looks_same(a, b):
    """Compare two pages: letters by their place, everything else and all colors by small averaged pictures."""
    if abs(a.rect.width-b.rect.width) > 1 or abs(a.rect.height-b.rect.height) > 1:
        return False
    cells = text_cells(a, b)
    if cells is None:
        return False
    large = [p.get_pixmap(matrix=pdf.Matrix(2, 2), colorspace=pdf.csRGB, alpha=False) for p in (a, b)]
    for halvings, far, skip in ((2, 35, cells), (3, 45, ())):
        x, y = (pdf.Pixmap(p, 0) for p in large)
        x.shrink(halvings)
        y.shrink(halvings)
        if (x.width, x.height) != (y.width, y.height):
            return False
        one, two, wide = x.samples, y.samples, x.stride
        if one == two:
            continue
        for at, (p, q) in enumerate(zip(one, two)):
            if abs(p-q) <= far or (at % wide//3, at//wide) in skip:
                continue
            near = [n for row in (-wide, 0, wide) for n in (at+row-3, at+row, at+row+3) if 0 <= n < len(one)]
            if not (min(two[n] for n in near)-far <= p <= max(two[n] for n in near)+far and min(one[n] for n in near)-far <= q <= max(one[n] for n in near)+far):
                return False
    return True


def letters(page):
    """The visible text as [(font name, glyph number, its characters)]."""
    found = []
    for span in page.get_texttrace():
        for code, glyph, *_ in span["chars"]:
            if glyph < 0 and found:     # One shape for two letters, such as fi.
                found[-1][2] += chr(code)
            elif glyph >= 0:
                found.append([span["font"], glyph, chr(code)])
    return found


def name_letters(source, drawn):
    """Tell the new fonts which character each shape is, so words can still be found and copied."""
    fonts, tables = {}, {}
    for old, new in zip(source, drawn):
        for xref, _, _, name, *_ in new.get_fonts(full=True):
            fonts.setdefault(name.split("+")[-1], set()).add(xref)
        before, after = letters(old), letters(new)
        if [x[1] for x in before] != [x[1] for x in after]:
            continue
        for name, glyph, text in before:
            text = " " if text == "\xa0" else text     # Searching expects normal spaces.
            if text.isprintable() and "\ufffd" not in text:
                tables.setdefault(name.split("+")[-1], {})[glyph] = text
    for name, table in tables.items():
        for xref in fonts.get(name, ()):
            if drawn.xref_get_key(xref, "Subtype")[1] != "/Type0":
                continue
            lines = [f"<{glyph:04x}> <{text.encode('utf-16-be').hex()}>" for glyph, text in sorted(table.items()) if glyph < 65536]
            parts = [f"{len(part)} beginbfchar\n"+"\n".join(part)+"\nendbfchar" for part in (lines[n:n+100] for n in range(0, len(lines), 100))]
            cmap = drawn.get_new_xref()
            drawn.update_object(cmap, "<<>>")
            drawn.update_stream(cmap, ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def\n"
                "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n"
                +"\n".join(parts)+"\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n").encode(), new=True)
            drawn.xref_set_key(xref, "ToUnicode", f"{cmap} 0 R")


def modern_fonts(doc):
    """PDF/A does not accept Type 1 fonts in the form the redrawing leaves them."""
    for xref in range(1, doc.xref_length()):
        kind, place = doc.xref_get_key(xref, "FontFile")
        if kind != "xref":
            continue
        data = screenfont.modern(pdf.Font(fontbuffer=doc.xref_stream(int(place.split()[0]))))
        fresh = doc.get_new_xref()
        doc.update_object(fresh, "<</Subtype/CIDFontType0C>>")
        doc.update_stream(fresh, data, new=True)
        doc.xref_set_key(xref, "FontFile", "null")
        doc.xref_set_key(xref, "FontFile3", f"{fresh} 0 R")


def same_words(a, b):
    """True unless words that could be found before can't be found in the new page."""
    before, after = (Counter(w[4].replace("\xa0", "") for w in p.get_text("words")) for p in (a, b))
    total = sum(before.values())
    return not total or sum((before-after).values()) <= max(2, total*.05)


def with_letters(old, new):
    """Redrawing keeps the joined shapes of Hindi and similar words, but not their letters. Add those again."""
    text = old.get_text()
    if joined.JOINED.search(text) and set(text.split())-set(new.get_text().split()):
        joined.restore(new, text)
    return same_words(old, new)


PRINT_INK = re.compile(rb"(?:[\d.]+\s+){4}[kK]\b|/DeviceCMYK\b")


def print_colors(doc):
    """True when printing inks (CMYK) are left somewhere, such as in a gradient. They have no fixed look on a screen."""
    for xref in range(1, doc.xref_length()):
        text = doc.xref_object(xref, compressed=True)
        if "/DeviceCMYK" in text:
            return True
        if doc.xref_is_stream(xref) and "/Subtype/Image" not in text and "/FontFile" not in text and "/Length1" not in text:
            if ("/BBox" in text or "/Contents" in text or text.count("/") < 4) and PRINT_INK.search(doc.xref_stream(xref) or b""):
                return True
    return False


def whole_fonts(doc, page):
    """True when every letter on the page has its shape inside the file."""
    sizes = {}
    for xref, kind, _, name, *_ in page.get_fonts(full=True):
        if kind == "n/a":
            return False
        try:
            sizes[name.split("+")[-1]] = pdf.Font(fontbuffer=doc.extract_font(xref)[3]).glyph_count
        except Exception:
            return False
    # Shape 0 is the empty box that stands for a missing letter.
    most = max(sizes.values(), default=0)
    return all(0 < glyph < most for _, glyph, _ in letters(page))


def safe_colors(doc, number):
    with pdf.open() as one:
        one.insert_pdf(doc, from_page=number, to_page=number, links=False, annots=False)
        return not print_colors(one)


def redraw(data, pages, folder):
    """The chosen pages drawn into a new file, or None when they contain something that can't be redrawn."""
    with pdf.open(data) as source:
        source.select(pages)
        try:
            drawn = pdf.open("pdf", source.convert_to_pdf())
        except Exception:
            return None
        if len(drawn) != len(pages):
            return None
        name_letters(source, drawn)
        modern_fonts(drawn)
        for page in drawn:
            page.recolor(3)
        file = Path(folder)/f"{pages[0]}-{len(pages)}.pdf"
        drawn.save(file)
        drawn.close()
        return pdf.open(file)


def picture_page(new, page, dpi=300):
    """Add a page as a picture, with its words on top as invisible text."""
    dpi = min(dpi, 4000*72/max(page.rect.width, page.rect.height))
    target = new.new_page(width=page.rect.width, height=page.rect.height)
    pix = page.get_pixmap(dpi=round(dpi), colorspace=pdf.csRGB, alpha=False)
    target.insert_image(target.rect, stream=pix.tobytes("jpeg", jpg_quality=90))
    turn, words = page.rotation_matrix, []
    for word in page.get_text("words"):
        box = (pdf.Rect(word[:4])*turn).normalize()
        if box.width > 1:
            words.append((box.x0, box.y1-box.height*.2, word[4], box.width, box.height))
    lettering.hide_words(target, words)


def when(value):
    """A PDF date as (PDF form, XMP form), or the present time."""
    digits = "".join(c for c in (value or "")[2:] if c.isdigit() or c in "+-Z")
    try:
        moment = datetime.strptime(digits[:14], "%Y%m%d%H%M%S")
        zone = digits[14:]
        moment = moment.replace(tzinfo=datetime.strptime(zone[:5], "%z").tzinfo) if zone[:1] in "+-" and len(zone) >= 5 else moment.astimezone()
    except ValueError:
        moment = datetime.now().astimezone()
    moment = moment.replace(microsecond=0)
    zone = moment.strftime("%z")
    return moment.strftime("D:%Y%m%d%H%M%S")+f"{zone[:3]}'{zone[3:5]}'", moment.isoformat()


def describe(new, info, title, producer):
    """Write the same facts in both places where a PDF keeps them, and declare PDF/A."""
    clean = lambda key: "".join(c for c in (info.get(key) or "") if c.isprintable()).strip()[:2000]
    created, now = when(info.get("creationDate")), when("")
    facts = {"title": clean("title") or title, "author": clean("author"), "subject": clean("subject"), "keywords": clean("keywords"),
             "creator": clean("creator") or producer, "producer": producer, "creationDate": created[0], "modDate": now[0]}
    new.set_metadata(facts)
    e = {k: escape(v) for k, v in facts.items()}
    alt = lambda tag, v: f'<dc:{tag}><rdf:Alt><rdf:li xml:lang="x-default">{v}</rdf:li></rdf:Alt></dc:{tag}>' if v else ""
    new.set_xml_metadata(f'''<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:pdf="http://ns.adobe.com/pdf/1.3/" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">
<pdfaid:part>2</pdfaid:part><pdfaid:conformance>B</pdfaid:conformance><dc:format>application/pdf</dc:format>
{alt("title", e["title"])}{f"<dc:creator><rdf:Seq><rdf:li>{e['author']}</rdf:li></rdf:Seq></dc:creator>" if e["author"] else ""}{alt("description", e["subject"])}
<xmp:CreateDate>{created[1]}</xmp:CreateDate><xmp:ModifyDate>{now[1]}</xmp:ModifyDate><xmp:MetadataDate>{now[1]}</xmp:MetadataDate><xmp:CreatorTool>{e["creator"]}</xmp:CreatorTool>
<pdf:Producer>{e["producer"]}</pdf:Producer>{f"<pdf:Keywords>{e['keywords']}</pdf:Keywords>" if e["keywords"] else ""}
</rdf:Description></rdf:RDF></x:xmpmeta>
<?xpacket end="w"?>''')
    # The colors of the file mean sRGB.
    icc, intent = new.get_new_xref(), new.get_new_xref()
    new.update_object(icc, "<</N 3>>")
    new.update_stream(icc, profile(), new=True)
    new.update_object(intent, f"<</Type/OutputIntent/S/GTS_PDFA1/OutputConditionIdentifier(sRGB)/Info(sRGB IEC61966-2.1)/DestOutputProfile {icc} 0 R>>")
    new.xref_set_key(new.pdf_catalog(), "OutputIntents", f"[{intent} 0 R]")


def contents(doc):
    """The bookmarks that lead to a page, without gaps between their levels."""
    kept, before = [], 0
    for level, name, page, *_ in doc.get_toc():
        if 1 <= page <= len(doc):
            before = min(level, before+1)
            kept.append([before, name[:500], page])
    return kept


def links(old, new):
    """Bring over links to web pages and to other pages."""
    for index in range(len(old)):
        source, target = old[index], new[index]
        for link in source.get_links():
            kind, box = link["kind"], pdf.Rect(link["from"])
            if kind == pdf.LINK_URI and len(link["uri"]) < 8000:
                fresh = {"kind": kind, "from": box, "uri": link["uri"]}
            elif kind == pdf.LINK_GOTO and 0 <= link["page"] < len(old):
                spot = link.get("to") or pdf.Point()
                fresh = {"kind": kind, "from": box, "page": link["page"], "to": pdf.Point(spot)}
            else:
                continue
            target.insert_link(fresh)
        for link in target.annot_xrefs():
            new.xref_set_key(link[0], "F", "4")


def make(doc, output, title, producer="MH PDF Editor", tick=None):
    """Write a PDF/A-2b copy of doc. Returns the numbers of the pages stored as pictures."""
    pictures, count = [], len(doc)
    for page in doc:
        if not 3 <= min(page.rect.width, page.rect.height) <= max(page.rect.width, page.rect.height) <= 14400:
            raise ValueError(f"Page {page.number+1} is too small or too large for an archive copy.")
    with TemporaryDirectory(prefix="MH-PDF-archive-", ignore_cleanup_errors=True) as folder, pdf.open() as new:
        data = Path(folder)/"source.pdf"
        doc.save(data, encryption=pdf.PDF_ENCRYPT_NONE)
        for start in range(0, count, STEP):
            stop = min(count, start+STEP)
            many = redraw(data, list(range(start, stop)), folder)
            inks = many and print_colors(many)
            for number in range(start, stop):
                # One page that can't be redrawn must not spoil the ones beside it.
                drawn, at = (many, number-start) if many else (redraw(data, [number], folder), 0)
                if (drawn and whole_fonts(drawn, drawn[at]) and (many and not inks or safe_colors(drawn, at))
                        and looks_same(doc[number], drawn[at]) and with_letters(doc[number], drawn[at])):
                    new.insert_pdf(drawn, from_page=at, to_page=at, links=False, annots=False)
                else:
                    picture_page(new, doc[number])
                    pictures.append(number)
                if drawn and not many:
                    drawn.close()
                if tick:
                    tick(number+1, count)
            if many:
                many.close()
        new.set_toc(contents(doc))
        links(doc, new)
        for xref in range(1, new.xref_length()):
            if new.xref_get_key(xref, "Subtype")[1] == "/CIDFontType2" and new.xref_get_key(xref, "CIDToGIDMap")[0] == "null":
                new.xref_set_key(xref, "CIDToGIDMap", "/Identity")
        describe(new, doc.metadata or {}, title, producer)
        part = Path(output).with_name(Path(output).name+".part")
        try:
            new.save(part, garbage=4, deflate=True, clean=False)
            with pdf.open(part, filetype="pdf") as check:
                if len(check) != count:
                    raise ValueError("The copy did not come out complete.")
            os.replace(part, output)
        finally:
            part.unlink(missing_ok=True)
    return pictures
