"""Find a font that keeps edited text looking like the original."""
from functools import lru_cache
from pathlib import Path
import os
import re

import pymupdf as pdf


def plain(name):
    name = name.split("+", 1)[-1].casefold()
    name = re.sub(r"\((truetype|opentype|all res)\)", "", name)
    name = re.sub(r"(psmt|mt|ps)(?=$|[-,])", "", name)
    name = re.sub(r"([-, ]?(regular|roman|normal|book))+$", "", name)
    return re.sub(r"[^a-z0-9]", "", name.replace("oblique", "italic"))


STANDARD = {"helvetica", "helveticabold", "helveticaitalic", "helveticabolditalic", "times", "timesbold", "timesitalic",
            "timesbolditalic", "courier", "courierbold", "courieritalic", "courierbolditalic"}


def variant(name, bold, italic):
    """The name of the same family in another weight or slant."""
    base = re.sub(r"[-, ]?(bold|italic|oblique|regular)+(mt)?", "", name.split("+", 1)[-1], flags=re.I)
    return base + ("-" if bold or italic else "") + ("Bold" if bold else "") + ("Italic" if italic else "")


@lru_cache(maxsize=1)
def installed():
    """Map simplified Windows font names to files."""
    found = {}
    try:
        import winreg
    except ImportError:
        return found
    folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for index in range(winreg.QueryInfoKey(key)[1]):
                    name, value, _ = winreg.EnumValue(key, index)
                    path = Path(value) if Path(value).is_absolute() else folder / value
                    # Collections hold several faces, so they cannot be matched by file alone.
                    if path.suffix.casefold() in (".ttf", ".otf"):
                        found.setdefault(plain(name), str(path))
        except OSError:
            continue
    return found


def screen_family(name):
    """The installed font to show while typing, so the editor resembles the page."""
    from PySide6.QtGui import QFontDatabase
    wanted = plain(variant(name, False, False))
    return next((family for family in QFontDatabase.families() if plain(family) == wanted), None)


def used_glyphs(page, name):
    """Which shape the page uses for each character of a font. Trimmed fonts often don't say it themselves."""
    wanted, found, mixed = plain(name), {}, set()
    for span in page.get_texttrace():
        if plain(span["font"]) == wanted:
            for char, glyph, *_ in span["chars"]:
                if glyph > 0 and char > 31 and found.setdefault(char, glyph) != glyph:
                    mixed.add(char)
    found = {char: glyph for char, glyph in found.items() if char not in mixed}
    if 160 in found:        # A fixed space looks like a normal one, which searching expects.
        fixed = found.pop(160)
        found.setdefault(32, fixed)
    return found


def completed(doc, page, name, data, text):
    """A trimmed font made usable for new text, if the document shows a shape for every letter."""
    from screenfont import rebuild
    needed = {ord(c) for c in text if not c.isspace()} | {32}
    glyphs = used_glyphs(page, name)
    for number in range(min(len(doc), 25)):
        if needed <= glyphs.keys():
            break
        if number != page.number:
            for char, glyph in used_glyphs(doc[number], name).items():
                glyphs.setdefault(char, glyph)
    if not needed <= glyphs.keys():
        return None
    font = pdf.Font(fontbuffer=data)
    if any(not 0 < glyph < font.glyph_count for glyph in glyphs.values()):
        return None
    label = re.sub(r"[^A-Za-z0-9,-]+", "-", re.sub(r"([-, ]?Regular)+$", "", name.split("+", 1)[-1])).strip("-")
    result = rebuild(font, label, glyphs, data)
    return result if covers(pdf.Font(fontbuffer=result), text) else None


def covers(font, text):
    return all(char.isspace() or font.has_glyph(ord(char)) for char in text)


def matching(doc, page, name, text):
    """Return font bytes that can draw the text in the named font, or None.

    The document's own font comes first. Windows fonts fill in for partial, subset fonts.
    """
    wanted = plain(name)
    for entry in page.get_fonts(full=True):
        if plain(entry[3]) != wanted:
            continue
        try:
            data = doc.extract_font(entry[0])[3]
            if data and covers(pdf.Font(fontbuffer=data), text):
                return data
            data = data and completed(doc, page, entry[3], data, text)
            if data:
                return data
        except Exception:
            continue
    path = installed().get(wanted)
    if path:
        try:
            if covers(pdf.Font(fontfile=path), text):
                return Path(path).read_bytes()
        except Exception:
            pass
    return None
