"""Turn other files into PDF, and PDF pages into other files. Everything runs on this computer."""
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import csv
import io
import json
import os
import re
import subprocess
import time

import pymupdf as pdf

import joined

OFFICE = {**dict.fromkeys((".doc", ".docx", ".docm", ".rtf", ".odt"), "word-pdf"),
          **dict.fromkeys((".xls", ".xlsx", ".xlsm", ".xlsb", ".ods"), "excel-pdf"),
          **dict.fromkeys((".ppt", ".pptx", ".pptm", ".pps", ".ppsx", ".odp"), "powerpoint-pdf")}
PROGRAM = {"word-pdf": "Word", "excel-pdf": "Excel", "powerpoint-pdf": "PowerPoint", "pictures-powerpoint": "PowerPoint"}
WEB = {".html", ".htm", ".mhtml"}
TEXT = {".txt", ".log", ".md", ".markdown", ".csv", ".tsv", ".json", ".xml", ".ini", ".yaml", ".yml"}
DIRECT = {".svg", ".xps", ".oxps", ".epub", ".mobi", ".fb2", ".cbz"}
PICTURES = {".jpg", ".jpeg", ".jfif", ".png", ".bmp", ".webp", ".tiff", ".tif", ".gif", ".ico", ".tga", ".ppm", ".heic", ".heif", ".hif"}
READABLE = {".pdf"} | set(OFFICE) | WEB | TEXT | DIRECT | PICTURES
FILTER = "All supported files (" + " ".join("*"+x for x in sorted(READABLE)) + ")"


class Cancelled(Exception):
    pass


def office_ready(kind):
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, PROGRAM[kind]+r".Application\CurVer"))
        return True
    except (ImportError, OSError):
        return False


def edge_path():
    for name in ("ProgramFiles(x86)", "ProgramFiles"):
        path = Path(os.environ.get(name, "C:/")) / "Microsoft/Edge/Application/msedge.exe"
        if path.exists():
            return path
    return None


def automation_processes():
    """Hidden Office programs that were started by another program, not by a person."""
    query = ("Get-CimInstance Win32_Process -Filter \"Name='WINWORD.EXE' or Name='EXCEL.EXE' or Name='POWERPNT.EXE'\" | "
             "Where-Object CommandLine -match 'Embedding' | ForEach-Object ProcessId")
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", query], capture_output=True,
                          text=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    return {int(x) for x in done.stdout.split() if x.isdigit()}


def run(command, tick=None, timeout=180):
    """Run a converter while the window stays responsive. Returns (exit code, error text)."""
    process = subprocess.Popen([str(c) for c in command], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    end = time.monotonic()+timeout
    while True:
        try:
            _, error = process.communicate(timeout=.08)
            return process.returncode, error.decode("utf-8", "replace").strip()
        except subprocess.TimeoutExpired:
            stopped = tick is not None and tick() is False
            if stopped or time.monotonic() > end:
                process.kill()
                process.communicate()
                if stopped:
                    raise Cancelled()
                raise ValueError("The conversion took too long and was stopped.")


def office(job, target, folder, tick=None):
    kind = job["kind"]
    if not office_ready(kind):
        raise ValueError(f"This conversion needs Microsoft {PROGRAM[kind]}, which isn’t installed on this computer.")
    note = Path(folder)/"job.json"
    note.write_text(json.dumps({**job, "target": str(target)}), encoding="utf-8")
    script = Path(__file__).resolve().parent/"assets"/"office.ps1"
    before = automation_processes()
    try:
        code, error = run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", script, "-Job", note], tick)
    except (Cancelled, ValueError):
        # Close only the hidden copy this conversion started.
        for process in automation_processes()-before:
            subprocess.run(["taskkill", "/f", "/pid", str(process)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        raise
    if code or not Path(target).exists():
        detail = error.splitlines()[0] if error else "No file was created."
        raise ValueError(f"Microsoft {PROGRAM[kind]} could not convert this file. {detail}")


# Other files to PDF

def read_text(path):
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def spaced(text):
    return escape(text).replace("\t", "    ").replace("  ", "&#160; ")


def text_html(text, columns=False):
    lines = "".join(f"<p>{spaced(line) or '&#160;'}</p>" for line in text.splitlines())
    return f"<div class='{'mono' if columns else 'plain'}'>{lines}</div>"


def inline_markdown(text):
    text = escape(text, quote=False)
    parts = re.split(r"(`[^`]+`)", text)
    for i, part in enumerate(parts):
        if part.startswith("`") and len(part) > 2:
            parts[i] = f"<code>{part[1:-1]}</code>"
            continue
        part = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", part)
        part = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"<u>\1</u>", part)
        part = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m[1] or m[2]}</b>", part)
        parts[i] = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<i>\1</i>", part)
    return "".join(parts)


def table_html(rows, header=True):
    width = max(map(len, rows), default=0)
    out = []
    for n, row in enumerate(rows):
        tag = "th" if header and n == 0 else "td"
        out.append("<tr>"+"".join(f"<{tag}>{cell or '&#160;'}</{tag}>" for cell in list(row)+[""]*(width-len(row)))+"</tr>")
    return "<table>"+"".join(out)+"</table>"


def markdown_html(text):
    """Headings, lists, tables, quotes, code and emphasis."""
    out, lines, i = [], text.splitlines(), 0
    special = re.compile(r"\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|>|```|\|)|\s*$|\s*([-*_])(\s*\2){2,}\s*$")
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(text_html("\n".join(code), True))
        elif match := re.match(r"\s*(#{1,6})\s+(.*?)\s*#*$", line):
            out.append(f"<h{len(match[1])}>{inline_markdown(match[2])}</h{len(match[1])}>")
        elif re.match(r"\s*([-*_])(\s*\1){2,}\s*$", line):
            out.append("<hr/>")
        elif match := re.match(r"\s*([-*+]|\d+[.)])\s+", line):
            tag = "ol" if match[1][0].isdigit() else "ul"
            items = []
            while i < len(lines) and (item := re.match(r"\s*([-*+]|\d+[.)])\s+(.*)", lines[i])):
                items.append(f"<li>{inline_markdown(item[2])}</li>")
                i += 1
            i -= 1
            out.append(f"<{tag}>{''.join(items)}</{tag}>")
        elif line.strip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append([inline_markdown(c) for c in cells])
                i += 1
            i -= 1
            out.append(table_html(rows))
        elif line.strip().startswith(">"):
            out.append(f"<blockquote>{inline_markdown(line.strip()[1:].strip())}</blockquote>")
        elif line.strip():
            words = [line.strip()]
            while i+1 < len(lines) and not special.match(lines[i+1]):
                i += 1
                words.append(lines[i].strip())
            out.append(f"<p>{inline_markdown(' '.join(words))}</p>")
        i += 1
    return "".join(out)


CSS = """
body {font-family:sans-serif;font-size:10.5pt;line-height:1.4;color:#1c2433}
p {margin:0 0 7pt 0} .plain p, .mono p {margin:0} .mono, code {font-family:monospace;font-size:9pt}
h1 {font-size:21pt;margin:4pt 0 9pt 0} h2 {font-size:16pt;margin:12pt 0 7pt 0} h3 {font-size:13pt;margin:10pt 0 5pt 0}
li {margin-bottom:3pt} blockquote {color:#5a6678;margin:0 0 7pt 14pt}
table {border-collapse:collapse;margin:4pt 0 10pt 0} td, th {border:0.6pt solid #aab4c6;padding:3pt 5pt;font-size:9pt}
th {font-weight:bold;background-color:#eaf0fb;text-align:left}
"""


def html_pdf(html, landscape=False):
    """Lay out simple HTML on A4 pages."""
    paper = pdf.paper_rect("a4-l" if landscape else "a4")
    area = paper + (45, 45, -45, -45)
    story, output = pdf.Story(html=html, user_css=CSS), io.BytesIO()
    writer = pdf.DocumentWriter(output)
    more, pages = 1, 0
    while more:
        if pages >= 5000:
            raise ValueError("This file is too long to convert.")
        device = writer.begin_page(paper)
        more, _ = story.place(area)
        story.draw(device)
        writer.end_page()
        pages += 1
    writer.close()
    return pdf.open("pdf", output.getvalue())


def text_page(path):
    """The contents of a text file as simple HTML, and whether it needs a wide page."""
    kind, text = Path(path).suffix.casefold(), read_text(path)
    if not text.strip():
        raise ValueError(f"{Path(path).name} is empty.")
    if kind in (".md", ".markdown"):
        return markdown_html(text), False
    if kind in (".csv", ".tsv"):
        try:
            dialect = csv.excel_tab if kind == ".tsv" else csv.Sniffer().sniff(text[:5000], ",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = [[escape(c) for c in row] for row in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in row)]
        parts = [rows[0:1]+rows[i:i+400] for i in range(1, max(2, len(rows)), 400)]
        return "".join(table_html(part) for part in parts), max(map(len, rows)) > 6
    aligned = kind != ".txt" or bool(re.search(r"\S(\t| {3,})\S", text))
    return text_html(text, aligned), False


def safe_page(path, work):
    """A copy of a web page that can't run scripts or load anything from the internet."""
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        data = b"\xef\xbb\xbf"+data.decode("utf-16", "replace").encode("utf-8")
    rules = "default-src 'none'; img-src file: data:; style-src file: data: 'unsafe-inline'; font-src file: data:"
    folder = path.parent.as_uri().rstrip("/")+"/"
    head = f'<meta http-equiv="Content-Security-Policy" content="{rules}"><base href="{escape(folder)}">'.encode("ascii")
    # Keep the doctype first, or the browser lays the page out in its old compatibility mode.
    start = re.match(rb"(?:\xef\xbb\xbf)?(?:\s|<!--.*?-->)*(?:<!doctype[^>]*>)?", data, re.I | re.S).end()
    copy = Path(work)/"page.html"
    copy.write_bytes(data[:start]+head+data[start:])
    return copy


def web_pdf(page, target, work, tick):
    """Print a local web page to a PDF with Microsoft Edge, without any internet access."""
    profile = TemporaryDirectory(dir=work, prefix="edge-")
    try:
        return _print_web_pdf(page, target, profile.name, tick)
    finally:
        # The Edge worker can retain database handles briefly after printing.
        deadline = time.monotonic()+8
        while True:
            try:
                profile.cleanup()
                break
            except OSError as exc:
                # Windows may also report a nonempty directory during shutdown.
                if getattr(exc, "winerror", None) not in (5, 32, 145) or time.monotonic() >= deadline:
                    raise
                time.sleep(.1)


def _print_web_pdf(page, target, profile, tick):
    code, _ = run([edge_path(), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
         "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>",
         f"--user-data-dir={profile}", "--no-pdf-header-footer",
         f"--print-to-pdf={target}", page.as_uri()], tick, 60)
    # Edge may hand off printing and exit while the worker is still writing.
    deadline = time.monotonic()+15
    while True:
        try:
            with target.open("rb") as stream:
                stream.seek(max(0, target.stat().st_size-64))
                if stream.read().rstrip().endswith(b"%%EOF"):
                    return True
        except (FileNotFoundError, PermissionError):
            if time.monotonic() >= deadline:
                return False
        if code or time.monotonic() >= deadline:
            return False
        if tick is not None and tick() is False:
            raise Cancelled()
        time.sleep(.08)


def to_pdf(path, temp, tick=None):
    """Convert any supported file and return an open PDF document."""
    path = Path(path).resolve()
    kind = path.suffix.casefold()
    if not path.exists():
        raise ValueError("This file has been moved or deleted: "+path.name)
    if kind in TEXT:
        html, wide = text_page(path)
        if joined.JOINED.search(html) and edge_path():
            # Edge stores the letters of Hindi and similar words so that they can be found and copied.
            with TemporaryDirectory(dir=temp, prefix="convert-", ignore_cleanup_errors=True) as work:
                page, target = Path(work)/"page.html", Path(work)/"result.pdf"
                page.write_text(f"<!doctype html><meta charset=utf-8><style>{CSS}@page{{size:A4{' landscape' if wide else ''};margin:45pt}}body{{margin:0}}</style>{html}", encoding="utf-8")
                if web_pdf(page, target, work, tick):
                    return pdf.open("pdf", target.read_bytes())
        return html_pdf(html, wide)
    if kind in DIRECT:
        with pdf.open(path) as source:
            return pdf.open("pdf", source.convert_to_pdf())
    if kind in PICTURES:
        from document import add_image_page
        from image_import import image_pages
        result = pdf.open()
        for frame in image_pages(path):
            add_image_page(result, frame)
        return result
    if kind not in OFFICE and kind not in WEB:
        raise ValueError(f"{kind or 'This type of file'} can’t be converted to PDF yet.")
    with TemporaryDirectory(dir=temp, prefix="convert-", ignore_cleanup_errors=True) as work:
        target = Path(work)/"result.pdf"
        if kind in OFFICE:
            office({"kind": OFFICE[kind], "source": str(path)}, target, work, tick)
        else:
            if not edge_path():
                raise ValueError("Web pages need Microsoft Edge, which isn’t installed on this computer.")
            page = path if kind == ".mhtml" else safe_page(path, work)
            if not web_pdf(page, target, work, tick):
                raise ValueError("Microsoft Edge could not convert this web page.")
        return pdf.open("pdf", target.read_bytes())


# PDF to other files

FONT_NAMES = (("times", "Times New Roman"), ("georgia", "Georgia"), ("cour", "Courier New"), ("mono", "Courier New"),
              ("calibri", "Calibri"), ("cambria", "Cambria"), ("verdana", "Verdana"), ("tahoma", "Tahoma"),
              ("devanagari", "Nirmala UI"), ("serif", "Times New Roman"), ("arial", "Arial"), ("helv", "Arial"))


def word_font(span):
    name = span["font"].split("+")[-1].casefold().replace("sansserif", "helv").replace("sans-serif", "helv")
    return next((real for part, real in FONT_NAMES if part in name),
                "Courier New" if span["flags"] & 8 else "Times New Roman" if span["flags"] & 4 else "Arial")


def clean_xml(text):
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", joined.clean(text)).replace("\xa0", " "), quote=False)


def word_run(span, text=None):
    text = clean_xml(span["text"] if text is None else text)
    size, font = max(2, round(span["size"]*2)), word_font(span)
    style = f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>'
    if span["flags"] & 16 or "bold" in span["font"].casefold():
        style += "<w:b/>"
    if span["flags"] & 2:
        style += "<w:i/>"
    style += f'<w:color w:val="{span["color"]:06X}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:r><w:rPr>{style}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def color_bands(page):
    """Filled areas that are dark enough to matter behind pale text."""
    bands = []
    for shape in page.get_drawings():
        fill = shape.get("fill")
        if fill and len(fill) == 3 and shape.get("fill_opacity", 1) > .5 and sum(fill)/3 < .75:
            bands.append((shape["rect"], "%02X%02X%02X" % tuple(round(c*255) for c in fill)))
    return bands


def readable_on_white(span):
    """Pale text without its colored band would vanish in Word, so give it dark ink."""
    value = span["color"]
    red, green, blue = value >> 16 & 255, value >> 8 & 255, value & 255
    if .3*red+.59*green+.11*blue > 195:
        return {**span, "color": 0x1C2433}
    return span


def word_paragraphs(block, area):
    """Join wrapped lines, and start a new paragraph after a short line or a change of size."""
    lines = [(pdf.Rect(line["bbox"]), [s for s in line["spans"] if s["text"]]) for line in block["lines"]]
    lines = [(box, spans) for box, spans in lines if any(s["text"].strip() for s in spans)]
    right = max((box.x1 for box, _ in lines), default=0)
    groups = []
    for box, spans in lines:
        previous = groups[-1][-1] if groups else None
        same_row = previous and abs(previous[0].y0-box.y0) < box.height*.4
        size = max(s["size"] for s in spans)
        joins = previous and (same_row or (previous[0].x1 > right-size*4 and box.y0-previous[0].y1 < size*.9
                              and abs(max(s["size"] for s in previous[1])-size) < 1))
        if joins:
            groups[-1].append((box, spans))
        else:
            groups.append([(box, spans)])
    for group in groups:
        runs = []
        for n, (box, spans) in enumerate(group):
            if n and runs and not runs[-1]["text"].endswith((" ", "-")):
                runs[-1] = {**runs[-1], "text": runs[-1]["text"]+" "}
            runs += [dict(s) for s in spans]
        whole = pdf.Rect(group[0][0])
        for box, _ in group[1:]:
            whole |= box
        middle = abs((whole.x0+whole.x1)/2-(area.x0+area.x1)/2) < 6 and whole.width < area.width*.8 and whole.x0 > area.x0+20
        align = "center" if middle else "right" if whole.x0 > area.x0+area.width*.55 and abs(whole.x1-area.x1) < 8 else ""
        indent = 0 if align else max(0, whole.x0-area.x0)
        yield whole, runs, align, indent


def picture_xml(number, width, height):
    cx, cy = round(width*12700), round(height*12700)
    return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:docPr id="{number}" name="Picture {number}"/><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr>'
            f'<pic:cNvPr id="{number}" name="image{number}.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
            f'<a:blip r:embed="rIdP{number}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')


def export_word(doc, pages, output, progress=None):
    """Write a Word file that keeps text styles, tables, pictures and page sizes."""
    pictures, body, found = [], [], False
    with pdf.open() as copy:
        # Work on upright copies so rotated pages read normally.
        for index in pages:
            copy.insert_pdf(doc, from_page=index, to_page=index)
        # Include filled form fields, signatures and stamps.
        copy.bake()
        for n, page in enumerate(copy):
            if progress and not progress(n, len(pages)):
                return False
            size = page.rect
            if page.rotation:
                page.remove_rotation()
            items, zones, bands = [], [], color_bands(page)
            for table in page.find_tables(strategy="lines", use_layout=False).tables:
                rows = [[(cell or "").strip() for cell in row] for row in table.extract()]
                if len(rows) > 1 and max(map(len, rows)) > 1 and any(any(row) for row in rows):
                    zones.append(pdf.Rect(table.bbox))
                    items.append((zones[-1].y0, zones[-1].x0, "table", rows, zones[-1]))
            content = page.get_text("dict", flags=pdf.TEXTFLAGS_DICT)["blocks"]
            boxes = [pdf.Rect(b["bbox"]) for b in content if b["type"] == 0]
            area = pdf.Rect(min((b.x0 for b in boxes), default=50), 0, max((b.x1 for b in boxes), default=size.width-50), size.height)
            area.x1 = max(area.x1, size.width-area.x0)
            for block in content:
                box = pdf.Rect(block["bbox"])
                if any(zone.contains(pdf.Point((box.x0+box.x1)/2, (box.y0+box.y1)/2)) for zone in zones):
                    continue
                if block["type"] == 0:
                    for place, runs, align, indent in word_paragraphs(block, area):
                        middle = pdf.Point((place.x0+place.x1)/2, (place.y0+place.y1)/2)
                        band = next((color for rect, color in reversed(bands) if rect.contains(middle)), "")
                        items.append((place.y0, place.x0, "text", (runs, align, indent, band), place))
                elif min(box.width, box.height) > 8:
                    shown = box & size
                    scale = min(3, max(1, block["width"]/max(1, box.width)))
                    pix = page.get_pixmap(clip=shown, matrix=pdf.Matrix(scale, scale), annots=False)
                    if not page.get_text(clip=shown).strip() or box.get_area() < size.get_area()*.8:
                        items.append((box.y0, box.x0, "picture", pix.tobytes("png"), shown))
            bottom = None
            for y, x, kind, value, box in sorted(items, key=lambda item: (round(item[0]/3), item[1])):
                band = value[3] if kind == "text" else ""
                gap = 0 if bottom is None else max(0, min(60, y-bottom))
                bottom = max(bottom or 0, box.y1)
                found = True
                if kind == "table":
                    count = max(map(len, value))
                    width = round(box.width*20/count)
                    rows = "".join("<w:tr>"+"".join(
                        f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr>'
                        + "".join(f'<w:p><w:r><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial"/><w:sz w:val="20"/></w:rPr>'
                                  f'<w:t xml:space="preserve">{clean_xml(line)}</w:t></w:r></w:p>' for line in (cell.split("\n") or [""]))
                        + "</w:tc>" for cell in row+[""]*(count-len(row)))+"</w:tr>" for row in value)
                    edges = "".join(f'<w:{e} w:val="single" w:sz="4" w:color="8A94A6"/>' for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
                    body.append(f'<w:tbl><w:tblPr><w:tblW w:w="{width*count}" w:type="dxa"/><w:tblBorders>{edges}</w:tblBorders></w:tblPr>'
                                f'<w:tblGrid>{f"""<w:gridCol w:w="{width}"/>"""*count}</w:tblGrid>{rows}</w:tbl><w:p/>')
                    continue
                if kind == "picture":
                    pictures.append(value)
                    room = min(1, (size.width-60)/box.width)
                    inner, align, indent = picture_xml(len(pictures), box.width*room, box.height*room), "", max(0, box.x0-area.x0)*(room == 1)
                else:
                    runs, align, indent, band = value
                    inner = "".join(word_run(run if band else readable_on_white(run)) for run in runs)
                style = f'<w:shd w:val="clear" w:color="auto" w:fill="{band}"/>' if band else ""
                style += f'<w:spacing w:before="{round(gap*20)}" w:after="0"/>'
                if indent > 2:
                    style += f'<w:ind w:left="{round(indent*20)}"/>'
                if align:
                    style += f'<w:jc w:val="{align}"/>'
                body.append(f"<w:p><w:pPr>{style}</w:pPr>{inner}</w:p>")
            wide, high = round(size.width*20), round(size.height*20)
            left = round(max(18, min(area.x0, 90))*20)
            section = (f'<w:sectPr><w:type w:val="nextPage"/><w:pgSz w:w="{wide}" w:h="{high}"'
                       + (' w:orient="landscape"' if wide > high else "")
                       + f'/><w:pgMar w:top="720" w:right="{min(left, 1000)}" w:bottom="500" w:left="{left}" w:header="300" w:footer="300" w:gutter="0"/></w:sectPr>')
            body.append(section if n == len(pages)-1 else f"<w:p><w:pPr><w:spacing w:after=\"0\" w:line=\"20\" w:lineRule=\"exact\"/>{section}</w:pPr></w:p>")
    if not found:
        raise ValueError("These pages have no text or pictures to export. Run Recognize text on scanned pages first.")
    names = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
             'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
             'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')
    base = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", head+'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("_rels/.rels", head+f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{base}/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr("word/_rels/document.xml.rels", head+'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rIdP{i}" Type="{base}/image" Target="media/image{i}.png"/>' for i in range(1, len(pictures)+1))+"</Relationships>")
        archive.writestr("word/document.xml", head+f"<w:document {names}><w:body>{''.join(body)}</w:body></w:document>")
        for i, data in enumerate(pictures, 1):
            archive.writestr(f"word/media/image{i}.png", data)
    return True


def plain_letters(html):
    """Hindi and similar letters as themselves, not as numbers, and without repeated vowel signs."""
    return joined.clean(re.sub(r"&#x([9a-d][0-9a-f]{2});", lambda m: chr(int(m[1], 16)), html))


def export_html(doc, pages, output, title):
    parts = [f'<section>{plain_letters(doc[i].get_text("xhtml"))}</section>' for i in pages]
    if not any(doc[i].get_text().strip() or doc[i].get_images() for i in pages):
        raise ValueError("These pages have no text or pictures to export.")
    Path(output).write_text(f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{escape(title)}</title><style>'
        "body{font-family:Segoe UI,Arial,sans-serif;max-width:850px;margin:2rem auto;padding:0 1rem;line-height:1.5}"
        "section{margin-bottom:2.5rem;border-bottom:1px solid #ccd}img{max-width:100%;height:auto}</style></head><body>"
        + "\n".join(parts)+"</body></html>", encoding="utf-8")


def export_markdown(doc, pages, output):
    """Text with headings guessed from letter size."""
    spans = [(round(s["size"], 1), len(s["text"])) for i in pages for b in doc[i].get_text("dict")["blocks"]
             for line in b.get("lines", []) for s in line["spans"] if s["text"].strip()]
    if not spans:
        raise ValueError("No selectable text. Run Recognize text on the scanned pages first.")
    weight = {}
    for size, length in spans:
        weight[size] = weight.get(size, 0)+length
    normal = max(weight, key=weight.get)
    larger = sorted((s for s in weight if s > normal*1.12), reverse=True)[:3]
    out = []
    for i in pages:
        for block in doc[i].get_text("dict", sort=True)["blocks"]:
            text, top = [], 0
            for line in block.get("lines", []):
                text.append("".join(s["text"] for s in line["spans"]).replace("\xa0", " ").strip())
                top = max([top]+[round(s["size"], 1) for s in line["spans"] if s["text"].strip()])
            words = re.sub(r"([\\`*_#|<>])", r"\\\1", joined.clean(" ".join(t for t in text if t)))
            words = re.sub(r"^[•●▪]\s*", "- ", words)
            if words:
                out.append("#"*(larger.index(top)+1)+" "+words if top in larger else words)
    Path(output).write_text("\n\n".join(out)+"\n", encoding="utf-8")


def export_pictures(doc, pages, folder):
    """Save each picture used on the pages once, in its original format when possible."""
    seen, count = set(), 0
    for index in pages:
        for image in doc[index].get_images(full=True):
            xref, mask = image[0], image[1]
            if xref in seen:
                continue
            seen.add(xref)
            if mask:
                base = pdf.Pixmap(doc, xref)
                if base.colorspace is None or base.colorspace.n != 3:
                    base = pdf.Pixmap(pdf.csRGB, base)
                if base.alpha:
                    base = pdf.Pixmap(base, 0)
                alpha = pdf.Pixmap(doc, mask)
                same = (alpha.width, alpha.height) == (base.width, base.height)
                data, kind = (pdf.Pixmap(base, alpha) if same else base).tobytes("png"), "png"
            else:
                found = doc.extract_image(xref)
                if not found:
                    continue
                data, kind = found["image"], found["ext"]
            count += 1
            (Path(folder)/f"page {index+1:03d} - picture {count:03d}.{kind}").write_bytes(data)
    if not count:
        raise ValueError("There are no separate pictures on these pages.")
    return count


def export_slides(doc, pages, output, temp, tick=None):
    """A presentation with one page picture per slide."""
    first = doc[pages[0]].rect
    scale = min(1, 4000/max(first.width, first.height))
    width, height = max(72, first.width*scale), max(72, first.height*scale)
    with TemporaryDirectory(dir=temp, prefix="slides-", ignore_cleanup_errors=True) as work:
        pictures = []
        for n, index in enumerate(pages):
            if tick and tick() is False:
                raise Cancelled()
            page = doc[index]
            size = page.rect
            path = Path(work)/f"{n}.png"
            page.get_pixmap(dpi=max(36, min(200, int(4000*72/max(size.width, size.height)))), alpha=False).save(str(path))
            fit = min(width/size.width, height/size.height)
            w, h = size.width*fit, size.height*fit
            pictures.append({"path": str(path), "left": (width-w)/2, "top": (height-h)/2, "width": w, "height": h})
        target = Path(work)/"slides.pptx"
        office({"kind": "pictures-powerpoint", "pictures": pictures, "width": width, "height": height}, target, work, tick)
        Path(output).write_bytes(target.read_bytes())
