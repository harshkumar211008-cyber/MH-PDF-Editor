"""Cut a PDF into parts by its bookmarks or by file size, and find headings for new bookmarks."""
from collections import Counter
import re

import pymupdf as pdf

import joined


def file_name(text, limit=70):
    """A title as a safe Windows file name."""
    text = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", text)
    return " ".join(text.split())[:limit].rstrip(". ") or "Part"


def begins_lower(page, y):
    """Is there something of the part before above this point?"""
    if y is None or y < page.rect.height*.2:
        return False
    return any(b[3] < y+2 and b[1] > page.rect.height*.08 and b[4].strip() for b in page.get_text("blocks"))


def by_bookmarks(doc, pages, level=1):
    """[(name, pages)] with a part for every bookmark of this level. A page where one part ends and the next begins is in both."""
    marks = []
    for depth, title, number, detail in doc.get_toc(False):
        if depth <= level and 0 < number <= len(doc):
            spot = detail.get("to") if detail.get("kind") == pdf.LINK_GOTO else None
            marks.append((number-1, spot.y if spot is not None else None, title.strip() or f"Page {number}"))
    marks.sort(key=lambda m: (m[0], m[1] or 0))
    if not marks:
        raise ValueError("This PDF has no bookmarks. Make them first with Document > Bookmarks > Find headings.")
    result = []
    if marks[0][0] > 0:
        result.append(("Start", list(range(marks[0][0]))))
    for n, (first, _, title) in enumerate(marks):
        last = len(doc)-1
        if n+1 < len(marks):
            following, y, _ = marks[n+1]
            last = following if following == first or begins_lower(doc[following], y) else following-1
        result.append((title, list(range(first, last+1))))
    wanted = set(pages)
    result = [(title, [p for p in part if p in wanted]) for title, part in result]
    return [(title, part) for title, part in result if part]


def by_size(pages, limit, size_of, tick=None):
    """[pages] so that size_of(pages) stays within limit. A single page can be larger, it then gets its own part."""
    result, start, usual = [], 0, 1
    while start < len(pages):
        good, bad = 1, len(pages)-start+1          # So many pages fit, so many don't.
        guess, tries = usual, 0
        while bad-good > 1:
            if tick and tick(start) is False:
                return None
            guess = max(good+1, min(bad-1, guess))
            size = size_of(pages[start:start+guess])
            if size <= limit:
                good = guess
            else:
                bad = guess
            tries += 1
            # Pages are mostly alike, so the size tells how many will fit. Halving is safer when they aren't.
            guess = int(guess*limit/max(size, 1)*.98) if tries < 4 else (good+bad)//2
        result.append(pages[start:start+good])
        start, usual = start+good, good
    return result


def headings(doc, tick=None):
    """Bookmarks made from the look of the text: [[level, title, page, y]]."""
    lines, sizes = [], Counter()
    for number in range(len(doc)):
        if tick and tick(number, number) is False:
            raise ValueError("Stopped. Nothing was changed.")
        page = doc[number]
        for block in page.get_text("dict", flags=pdf.TEXT_PRESERVE_WHITESPACE | pdf.TEXT_PRESERVE_LIGATURES)["blocks"]:
            rows = []
            for line in block.get("lines", []):
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans or abs(line["dir"][1]) > .01 and not page.rotation:
                    continue
                words = joined.clean(" ".join("".join(s["text"] for s in line["spans"]).split()))
                count = Counter()
                for s in spans:
                    count[round(s["size"]*2)/2] += len(s["text"].strip())
                sizes.update(count)
                bold = all(s["flags"] & pdf.TEXT_FONT_BOLD or "bold" in s["font"].casefold() for s in spans)
                box = (pdf.Rect(line["bbox"])*page.rotation_matrix).normalize()
                rows.append((words, max(count, key=count.get), bold, box))
            # Lines of one look that follow each other are one title. Pieces side by side are one line.
            group = []
            for row in rows:
                if group and row[1:3] == group[-1][1:3] and row[3].y0-group[-1][3].y1 < row[1]:
                    group.append(row)
                else:
                    if group:
                        lines.append((number, group, len(rows) == len(group)))
                    group = [row]
            if group:
                lines.append((number, group, len(rows) == len(group)))
    if not sizes:
        return []
    usual = sizes.most_common(1)[0][0]
    found = []
    for number, group, alone in lines:
        title = " ".join(row[0] for row in group)
        size, bold = group[0][1:3]
        if len(group) > 3 or not 2 <= len(title) <= 120 or not re.search(r"[^\W\d_]", title) or title[-1] in ".,;" and not re.match(r"[\dIVX]+[.)]", title):
            continue
        if size >= usual*1.14 or bold and alone and size >= usual*.98:
            found.append((number, title, size, bold, group[0][3].y0))
    # A running title is the same on many pages. Only its number may differ, but then it stands at the edge of the page.
    exact = Counter((title, round(y/8)) for _, title, _, _, y in found)
    alike = Counter((re.sub(r"\d+", "#", title), round(y/8)) for _, title, _, _, y in found)
    def running(number, title, y):
        height = doc[number].rect.height
        edge = y < height*.06 or y > height*.92
        return exact[(title, round(y/8))] > 2 or edge and alike[(re.sub(r"\d+", "#", title), round(y/8))] > 2
    found = [f for f in found if not running(f[0], f[1], f[4])]
    # The larger the letters, the higher the level. Bold lines of the usual size come last.
    rank = lambda size: size if size >= usual*1.14 else 0
    looks = sorted({rank(size) for _, _, size, _, _ in found}, reverse=True)
    result, depth = [], 0
    for number, title, size, _, y in found:
        level = min(4, 1+looks.index(rank(size)))
        depth = level = min(level, depth+1)
        result.append([level, title, number+1, max(0, y-6)])
    return result
