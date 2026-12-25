"""Local PDF operations. All drawing coordinates are in displayed page points."""
from dataclasses import dataclass
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
import os
import hashlib
import re

import pymupdf as pdf
import redaction

import joined
import protection


class PasswordRequired(ValueError):
    pass


def open_pdf(path, password=None):
    data = Path(path).read_bytes()
    doc = pdf.open(stream=data, filetype="pdf")
    try:
        if not doc.is_pdf or not len(doc):
            raise ValueError("Choose a PDF with at least one page.")
        if doc.needs_pass or doc.metadata.get("encryption"):
            access = doc.authenticate(password) if password else 0
            if not access:
                raise PasswordRequired("Enter the PDF password." if password is None
                                       else "Incorrect password. Please try again.")
            required = (pdf.PDF_PERM_MODIFY | pdf.PDF_PERM_COPY | pdf.PDF_PERM_ASSEMBLE |
                        pdf.PDF_PERM_ANNOTATE | pdf.PDF_PERM_PRINT | pdf.PDF_PERM_PRINT_HQ |
                        pdf.PDF_PERM_FORM | pdf.PDF_PERM_ACCESSIBILITY)
            if not access & 4 and doc.permissions & required != required:
                raise PasswordRequired("This PDF limits what readers can change. Enter its full-access password to edit it.")
        if doc.get_sigflags() > 0:
            doc.signed_digest = hashlib.sha256(data).digest()
        return doc
    except Exception:
        doc.close()
        raise


def write_copy(doc, path, password=None, **packing):
    """Verify the new PDF before replacing anything at the destination."""
    path = Path(path)
    options = {}
    if password is not None:
        protection.check(password)
        options = protection.options(password)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as f:
            temp = Path(f.name)
            # Cleaning up renumbers everything in a file. The open document must keep its numbers,
            # or the page view would act on the wrong item after saving.
            with pdf.open(stream=raw_bytes(doc), filetype="pdf") as twin:
                data = twin.tobytes(garbage=3, deflate=True, **packing, **options)
                digest = hashlib.sha256(data).digest() if doc.get_sigflags() > 0 else None
                f.write(data)
                del data
        with pdf.open(temp, filetype="pdf") as check:
            if password is not None:
                locked = check.needs_pass or not options["user_pw"]
                reader = check.authenticate(options["user_pw"]) & 2
                limits = check.permissions & protection.FULL & ~options["permissions"]
                if options["user_pw"] == options["owner_pw"]:
                    limits = 0
                if not (locked and reader and check.authenticate(options["owner_pw"]) & 4) or limits:
                    raise ValueError("Password verification failed. The file was not saved.")
            if len(check) != len(doc) or not check.is_pdf:
                raise ValueError("The exported document could not be verified.")
        os.replace(temp, path)
        return digest
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def page_range(spec, count):
    result = []
    for part in spec.split(","):
        m = re.fullmatch(r"\s*(\d+)(?:\s*-\s*(\d+))?\s*", part)
        if not m:
            raise ValueError("Enter page numbers or ranges such as 1, 3-5.")
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= a <= b <= count:
            raise ValueError(f"Choose pages from 1 to {count}, in ascending ranges.")
        result.extend(range(a - 1, b))
    return list(dict.fromkeys(result))


def add_image_page(doc, data):
    with pdf.open(stream=data, filetype="jpeg" if data[:2] == b"\xff\xd8" else "png") as source:
        shape = source[0].rect
    w, h = (842, 595) if shape.width > shape.height else (595, 842)
    page = doc.new_page(width=w, height=h)
    page.insert_image(pdf.Rect(18, 18, w-18, h-18), stream=data)


def raw_bytes(doc):
    """The document as it is in memory. Much faster than tobytes() on files with many objects."""
    options = pdf.mupdf.PdfWriteOptions()
    options.do_encrypt = pdf.PDF_ENCRYPT_NONE
    buffer = pdf.mupdf.fz_new_buffer(1 << 16)
    output = pdf.mupdf.FzOutput(buffer)
    pdf.mupdf.pdf_write_document(pdf._as_pdf_document(doc), output, options)
    output.fz_close_output()
    return bytes(pdf.mupdf.fz_buffer_extract(buffer))


@dataclass
class Snapshot:
    """A document state, split at object boundaries so states share unchanged parts."""
    parts: list
    index: int
    revision: int

    @property
    def data(self):
        return b"endobj".join(self.parts)


UNDO_STEPS, UNDO_BYTES = 100, 320 * 1024**2


def undo_size(snapshots):
    """Memory used by a history. A part shared by several states counts once."""
    unique = {id(part): len(part) for state in snapshots for part in state.parts}
    return sum(unique.values())


class Document:
    def __init__(self, doc, new=False, password=None):
        self.password = password
        self.pdf = doc
        self.index = self.rev = self.serial = 0
        self.saved = -1 if new else 0
        self.past, self.future = [], []

    @property
    def page(self):
        return self.pdf[self.index]

    @property
    def dirty(self):
        return self.saved != self.rev

    def snapshot(self):
        # No recompression or cleanup here: that made each edit in a large file slow.
        parts = raw_bytes(self.pdf).split(b"endobj")
        previous = self.past[-1] if self.past else self.future[-1] if self.future else None
        if previous:
            known = {part: part for part in previous.parts if len(part) > 200}
            parts = [known.get(part, part) if len(part) > 200 else part for part in parts]
        return Snapshot(parts, self.index, self.rev)

    def restore(self, snapshot):
        restored = pdf.open(stream=snapshot.data, filetype="pdf")
        self.pdf.close()
        self.pdf = restored
        self.index, self.rev = snapshot.index, snapshot.revision

    def change(self, action):
        old = self.snapshot()
        try:
            action()
            self.index = min(self.index, len(self.pdf)-1)
            self.page.rect
        except Exception:
            self.restore(old)
            raise
        self.past.append(old)
        while len(self.past) > 1 and (len(self.past) > UNDO_STEPS or undo_size(self.past) > UNDO_BYTES):
            self.past.pop(0)
        self.future.clear()
        self.serial += 1
        self.rev = self.serial

    def travel(self, redo=False):
        source, dest = (self.future, self.past) if redo else (self.past, self.future)
        if source:
            dest.append(self.snapshot())
            self.restore(source.pop())

    def move(self, delta):
        target = self.index + delta
        if not 0 <= target < len(self.pdf):
            return
        # Swapping adjacent pages is always a move to an earlier position.
        self.pdf.move_page(max(target, self.index), min(target, self.index))
        self.index = target

    def insert_blank(self):
        size = self.page.rect
        self.pdf.new_page(pno=self.index + 1, width=size.width, height=size.height)
        self.index += 1

    def duplicate(self):
        self.pdf.fullcopy_page(self.index, self.index + 1 if self.index+1 < len(self.pdf) else -1)
        self.index += 1

    def extract(self, pages, path):
        with pdf.open() as out:
            for i, n in enumerate(pages):
                out.insert_pdf(self.pdf, from_page=n, to_page=n, final=int(i == len(pages)-1))
            write_copy(out, path, self.password)

    def export_parts(self, root, stem, pages, split, progress):
        import parts
        if split == "bookmarks":
            groups = parts.by_bookmarks(self.pdf, pages)
        else:
            trial = root / "trial.pdf"
            def size_of(some):
                self.extract(some, trial)
                return trial.stat().st_size
            groups = parts.by_size(pages, split, size_of, (lambda done: progress(done, len(pages))) if progress else None)
            trial.unlink(missing_ok=True)
            if groups is None:
                return False
            groups = [(f"part {n+1}", group) for n, group in enumerate(groups)]
        width = max(2, len(str(len(groups))))
        for n, (title, group) in enumerate(groups):
            if progress and not progress(min(n, len(pages)-1), len(pages)):
                return False
            name = f"{n+1:0{width}d} - {parts.file_name(title)}" if split == "bookmarks" else f"{stem} - part {n+1:0{width}d}"
            self.extract(group, root / (name + ".pdf"))
        return True

    def export(self, folder, stem, pages, kind, group=1, dpi=150, progress=None, table_strategy='lines', split=None):
        """Publish a new folder only once all selected pages have been exported.

        split is None, "bookmarks" or a number of bytes that each PDF may have.
        """
        if not pages or group < 1 or kind not in ("pdf", "png", "jpg", "txt", "docx", "xlsx", "pptx", "html", "md", "pictures"):
            raise ValueError("Choose pages and a valid export format.")
        folder = Path(folder)
        suffix = {"pdf": "split", "pictures": "pictures", "pptx": "PowerPoint", "html": "web page", "md": "Markdown"}.get(kind, kind.upper())
        target = folder / f"{stem} - {suffix}"
        number = 2
        while target.exists():
            target = folder / f"{stem} - {suffix} ({number})"
            number += 1
        width = max(3, len(str(len(self.pdf))))
        step = group if kind == "pdf" else 1
        with TemporaryDirectory(dir=folder, prefix=".mh-export-") as work:
            root = Path(work)
            if kind=="docx":
                from convert import export_word
                if not export_word(self.pdf,pages,root / (stem + ".docx"),progress):
                    return None
            elif kind=="xlsx":
                from table_export import export_tables
                if export_tables(self.pdf,pages,root / (stem+".xlsx"),table_strategy,progress) is None:
                    return None
            elif kind in ("pptx","html","md","pictures"):
                import convert
                if progress and not progress(0, len(pages)):
                    return None
                if kind=="pptx":
                    try:
                        convert.export_slides(self.pdf,pages,root / (stem+".pptx"),root,
                                              (lambda: progress(0,len(pages))) if progress else None)
                    except convert.Cancelled:
                        return None
                elif kind=="html":
                    convert.export_html(self.pdf,pages,root / (stem+".html"),stem)
                elif kind=="md":
                    convert.export_markdown(self.pdf,pages,root / (stem+".md"))
                else:
                    convert.export_pictures(self.pdf,pages,root)
            page_outputs = pages if kind in ("pdf","png","jpg","txt") else []
            if kind == "pdf" and split:
                if not self.export_parts(root, stem, pages, split, progress):
                    return None
                page_outputs = []
            for offset in range(0, len(page_outputs), step):
                if progress and not progress(offset, len(pages)):
                    return None
                batch = pages[offset:offset+step]
                index = batch[0]
                name = f"{stem} - {index+1:0{width}d}"
                if kind == "pdf":
                    if group > 1:
                        name = f"{stem} - part {offset//group+1:0{width}d}"
                    self.extract(batch, root / (name + ".pdf"))
                elif kind == "txt":
                    with (root / (stem + ".txt")).open("a", encoding="utf-8") as output:
                        if offset:
                            output.write("\n\f\n")
                        output.write(joined.clean(self.pdf[index].get_text("text", sort=True)))
                else:
                    page = self.pdf[index]
                    size = page.rect
                    if size.get_area() * (dpi/72)**2 > 60_000_000 or max(size.width,size.height)*dpi/72 > 32000:
                        raise ValueError(f"Page {index+1} is too large. Try a lower resolution.")
                    page.get_pixmap(dpi=dpi, alpha=False).save(str(root / (name + "." + kind)))
            if progress and not progress(len(pages), len(pages)):
                return None
            root.rename(target)
        return target


def content_text(page, flags):
    """Page text without the text shown by annotations and form fields."""
    turn = page.rotation
    if turn:
        page.set_rotation(0)
    try:
        return pdf.TextPage(page.get_displaylist(annots=0).get_textpage(flags)).extractDICT()
    finally:
        if turn:
            page.set_rotation(turn)


def segments(page):
    flags = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
    for block in content_text(page, flags)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                span["text"] = span["text"].replace("\xa0"," ")
                if span["text"].strip() and span.get("alpha",255):
                    direction = tuple(round(v,4) for v in line["dir"])
                    angle = {(1,0):0,(0,-1):90,(-1,0):180,(0,1):270}.get(direction)
                    rect = pdf.Rect(span["bbox"])
                    # Calculate a one-em hit area relative to the baseline.
                    # Using MuPDF's small-glyph setting inverts this at 180 degrees.
                    x,y = span["origin"]
                    size = span["size"]
                    if angle==0:
                        rect.y0,rect.y1 = y-.8*size,y+.2*size
                    elif angle==180:
                        rect.y0,rect.y1 = y-.2*size,y+.8*size
                    elif angle==90:
                        rect.x0,rect.x1 = x-.8*size,x+.2*size
                    elif angle==270:
                        rect.x0,rect.x1 = x-.2*size,x+.8*size
                    yield {**span, "angle":angle, "hit":rect,
                           "display":rect * page.rotation_matrix}


def replace_span(page, span):
    if any(page.annots(types=[pdf.PDF_ANNOT_REDACT])):
        raise ValueError("Resolve pending redactions before editing existing text.")
    box = span["hit"]
    # A narrow strip through the glyphs avoids touching the lines above and below.
    if span["angle"] in (90,270):
        strip = pdf.Rect(box.x0+box.width*.42,box.y0+.1,box.x0+box.width*.58,box.y1-.1)
    else:
        strip = pdf.Rect(box.x0 + .1, box.y0 + box.height*.42,
                         box.x1 - .1, box.y0 + box.height*.58)
    before = page.get_text("text")
    page.add_redact_annot(strip, fill=False, cross_out=False)
    redaction.apply(page, images=0, graphics=0)
    after = page.get_text("text")
    clean = lambda s: "".join(s.split())
    old, new, removed = clean(before), clean(after), clean(span["text"])
    if not any(old[:m.start()]+old[m.end():] == new for m in re.finditer(re.escape(removed),old)):
        raise ValueError("This text overlaps other content or uses a complex layout. "
                         "The change was cancelled to protect the surrounding text.")


FONTS = {
    "Helvetica": ("helv", "hebo", "heit", "hebi"),
    "Times": ("tiro", "tibo", "tiit", "tibi"),
    "Courier": ("cour", "cobo", "coit", "cobi"),
}


def write_unicode(page, point, bounds, rotate, text, size, family, bold, italic, color):
    # MuPDF's HTML renderer supplies shaping and fallback fonts for other scripts.
    font = {"Helvetica":"sans-serif", "Times":"serif", "Courier":"monospace"}[family]
    ink = "#" + "".join(f"{round(c*255):02x}" for c in color)
    css = (f"body {{ margin:0; padding:0; color:{ink}; font-family:{font}; "
           f"font-size:{size}pt; line-height:1.25; font-weight:{'bold' if bold else 'normal'}; "
           f"font-style:{'italic' if italic else 'normal'}; }}")
    box = pdf.Rect(point.x, max(0,point.y-size*.925), bounds.x1, bounds.y1)
    if rotate:
        box = box * page.derotation_matrix
    markup = "<br>".join(escape(line).replace(" ","&#160;") for line in text.expandtabs(4).split("\n"))
    spare, _ = joined.insert(page, box, markup, text, css=css, rotate=rotate, scale_low=1)
    if spare < 0:
        raise ValueError("The text does not fit on the page. Try a smaller font size.")


def write_text(page, pos, span, text, size, family, bold, italic, color, offset=(0,0), fontdata=None):
    if not span and not text.strip():
        raise ValueError("Enter some text first.")
    name = FONTS[family][int(bold) + 2*int(italic)]
    custom = pdf.Font(fontbuffer=fontdata) if fontdata else None
    if text.strip():
        lines = text.expandtabs(4).split("\n")
        if span and span["angle"]==0:
            point = pdf.Point(span["origin"])
            bounds = page.rect * page.derotation_matrix
            rotate = 0
        elif span and span["angle"]==page.rotation:
            point = pdf.Point(span["origin"]) * page.rotation_matrix
            bounds = page.rect
            rotate = page.rotation
        elif span:
            raise ValueError("Rotate the page until this text is horizontal, then try again.")
        else:
            point = pdf.Point(pos[0], pos[1]+size)
            bounds = page.rect
            rotate = page.rotation
        if any(offset):
            delta = pdf.Point(offset)
            if not rotate and page.rotation:
                matrix = page.derotation_matrix
                delta = delta * matrix - pdf.Point(0,0)*matrix
            point += delta
            if point.x<0 or point.y<size*.7 or point.y>=bounds.y1 or point.x>=bounds.x1:
                raise ValueError("The new position is outside the page.")
        if not text.isascii() and not custom:
            if span:
                replace_span(page,span)
            return write_unicode(page,point,bounds,rotate,text,size,family,bold,italic,color)
        width = max(custom.text_length(s, size) if custom else
                    pdf.get_text_length(s, fontname=name, fontsize=size) for s in lines)
        if point.x+width > bounds.x1+.5 or point.y+size*(1.25*(len(lines)-1)+.25) > bounds.y1+.5:
            raise ValueError("The text would extend off the page. Use a smaller size or a line break.")
        if rotate:
            point = point * page.derotation_matrix
    if span:
        replace_span(page, span)
    if text.strip():
        if custom:
            used = {entry[4] for entry in page.get_fonts()}
            name = next(f"MHF{n}" for n in range(10000) if f"MHF{n}" not in used)
            page.insert_font(fontname=name, fontbuffer=fontdata)
        page.insert_text(point, lines, fontname=name, fontsize=size, color=color,
                         lineheight=1.25, rotate=rotate)


def draw(page, mode, coords, color, width, image=None):
    matrix = page.derotation_matrix
    points = [pdf.Point(x, y) * matrix for x, y in coords]
    if mode == "Draw":
        page.draw_polyline(points, color=color, width=width, lineCap=1, lineJoin=1)
        return
    box = pdf.Rect(points[0], points[-1]).normalize()
    if mode == "Line":
        page.draw_line(points[0], points[-1], color=color, width=width)
    elif mode == "Highlight":
        page.draw_rect(box, color=None, fill=color, fill_opacity=.4, width=0)
    elif mode == "Box":
        page.draw_rect(box, color=color, width=width)
    elif mode == "Whiteout":
        page.draw_rect(box, color=None, fill=(1, 1, 1), width=0)
    elif mode in ("Image", "Sign"):
        page.insert_image(box, stream=image, rotate=page.rotation)
    else:
        raise ValueError("Unknown tool")

