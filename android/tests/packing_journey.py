"""Black-box check for the published APK. Only run on a fresh GitHub emulator."""
from pathlib import Path
from io import BytesIO
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET

from PIL import Image
from pypdf import PdfReader

OUT = Path("/tmp/packing-test")
APP = "com.mh.pdfeditor"
SOURCE = "/sdcard/Download/Packing-list.pdf"
COPY = "/sdcard/Download/MH-copy.pdf"


def adb(*args):
    return subprocess.check_output(["adb", *map(str, args)], timeout=20)


def shell(*args):
    return adb("shell", *args).decode().strip()


def snapshot(name):
    raw = adb("exec-out", "screencap", "-p")
    (OUT / (name + ".png")).write_bytes(raw)
    return Image.open(BytesIO(raw)).convert("RGB")


def tree():
    shell("uiautomator", "dump", "/sdcard/packing-test.xml")
    return list(ET.fromstring(adb("exec-out", "cat", "/sdcard/packing-test.xml")).iter("node"))


def node(title, attempts=4):
    for _ in range(attempts):
        nodes = tree()
        for item in nodes:
            if title.casefold() in [item.get(k, "").casefold() for k in ("text", "content-desc")]:
                return item
        time.sleep(.5)
    raise AssertionError((title, [i.get("text") or i.get("content-desc") for i in nodes]))


def tap(x, y):
    shell("input", "tap", round(x), round(y))
    time.sleep(.8)


def press(title):
    print("Tap", title, flush=True)
    item = node(title)
    assert item.get("enabled") == "true", title
    x, y, r, b = map(int, re.findall(r"-?\d+", item.get("bounds")))
    tap((x+r)/2, (y+b)/2)


def page(name):
    # Locate the white PDF against the editor's grey canvas after keyboard/toolbar resizing.
    image = snapshot(name)
    w, h = image.size
    pixels = image.load()
    bands = []
    for y in range(h):
        if min(pixels[int(.57*w), y]) >= 250 and max(pixels[4, y]) < 249:
            if not bands or y != bands[-1][1]+1:
                bands.append([y, y])
            bands[-1][1] = y
    top, bottom = max(bands, key=lambda b: b[1]-b[0])
    middle = (top+bottom)//2
    left = next(x for x in range(w) if min(pixels[x, middle]) >= 250)
    width = w-2*left
    assert abs((bottom-top)/width - 842/595) < .03, (name, top, bottom, width)
    return image, left, top, width, bottom-top


def paper_tap(name, y):
    _, left, top, width, height = page(name)
    tap(left+.19*width, top+y*height)
    time.sleep(.5)


def type_text(text):
    shell("input", "text", text.replace(" ", "%s"))
    time.sleep(.4)


def stripes(name):
    image, x, y, w, h = page(name)
    return [image.crop((int(x+w*.16), int(y+h*t), int(x+w*.4), int(y+h*(t+.05)))).convert("L")
            for t in (.25, .48)]


def choose_document(title):
    press("Open PDF")
    press("Show roots")
    press("Downloads")
    for attempt in range(3):
        rows = tree()
        if any(i.get("text") == "Save copy" for i in rows):
            break
        names = [i for i in rows if i.get("text") == title]
        print("Document row", [i.attrib for i in names], flush=True)
        if names:
            x, y, r, b = map(int, re.findall(r"-?\d+", names[-1].get("bounds")))
            tap(x+min(60,(r-x)/2), (y+b)/2)
        time.sleep(1)
    node("Save copy")


def run():
    assert os.environ.get("GITHUB_ACTIONS") == "true" and shell("getprop", "ro.kernel.qemu") == "1"
    OUT.mkdir()
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    sheet = writer.add_blank_page(width=595, height=842)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    sheet["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 24 Tf 80 760 Td (Packing list) Tj ET\n")
    sheet[NameObject("/Contents")] = writer._add_object(stream)
    src = OUT/"Packing-list.pdf"
    writer.write(str(src))
    adb("push", src, SOURCE)
    shell("am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d", "file://"+SOURCE)
    shell("am", "start", "-W", "-n", APP+"/.Main")
    time.sleep(3)
    choose_document(src.name)
    press("Add text")
    paper_tap("01-empty", .26)
    type_text("Box 101")
    node("Box 101")
    paper_tap("02-typing", .49)
    node("Done")
    type_text("Box 101")
    node("Box 101")
    press("View")
    before = stripes("03-identical")
    assert all(min(s.getdata()) < 100 for s in before)
    press("Edit text")
    paper_tap("04-edit", .269)
    node("Box 101")
    shell("input", "keyevent", "KEYCODE_MOVE_END", "KEYCODE_DEL")
    type_text("2")
    node("Box 102")
    press("View")
    changed = stripes("05-changed")
    assert before[0].tobytes() != changed[0].tobytes()
    assert before[1].tobytes() == changed[1].tobytes()
    for action, expected in [("Undo", before), ("Redo", changed)]:
        press(action)
        actual = stripes(action)
        assert all(a.tobytes() == b.tobytes() for a, b in zip(actual, expected)), action
    press("Save copy")
    press("Save")
    node("Save copy")
    time.sleep(1)
    target = OUT/"MH-copy.pdf"
    adb("pull", COPY, target)
    assert adb("exec-out", "cat", SOURCE) == src.read_bytes()
    reader = PdfReader(target, strict=True)
    assert len(reader.pages) == 1
    saved = reader.pages[0]
    words = saved.extract_text()
    assert all(words.count(t) == 1 for t in ["Packing list", "Box 101", "Box 102"]), words
    labels = sorted([json.loads(item.get_object()["/MHLabel"]) for item in saved["/Contents"]
                     if "/MHLabel" in item.get_object()], key=lambda l: l[2])
    assert [a[0] for a in labels] == ["Box 102", "Box 101"], labels
    for label, y in zip(labels, [.26, .49]):
        assert abs(label[1]-.19)<.005 and abs(label[2]-y)<.005, label
    press("Close PDF")
    press("MH-copy.pdf")
    node("Save copy")
    reopened = stripes("06-reopened")
    assert all(a.tobytes() == b.tobytes() for a, b in zip(reopened, changed))
    press("Add text")
    paper_tap("07-second", .499)
    node("Box 101")
    shell("input", "keyevent", "KEYCODE_MOVE_END")
    type_text(" B")
    node("Box 101 B")
    press("View")
    final = stripes("08-final")
    assert final[0].tobytes() == changed[0].tobytes()
    assert final[1].tobytes() != changed[1].tobytes()
    assert adb("exec-out", "cat", SOURCE) == src.read_bytes()
    print("PACKING_LIST_PASS", labels)


if __name__ == "__main__":
    try:
        run()
    except Exception:
        if OUT.is_dir():
            snapshot("error")
            print(shell("logcat", "-d", "-s", "DocumentsUI:W", "MHPDF:W", "DocumentsActivity:W")[-900:])
        raise
