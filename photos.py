"""Read photos, including the HEIC photos of iPhones, which Windows decodes for us."""
import ctypes
import re
from ctypes import POINTER, byref, c_int, c_uint, c_void_p, c_wchar_p
from pathlib import Path
from uuid import UUID

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader

HEIC = (".heic", ".heif", ".hif")
BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"}
NEEDED = ("Windows can’t read this HEIC photo yet. Install “HEIF Image Extensions” and “HEVC Video Extensions” from the Microsoft Store, "
          "or save the photo as JPG first.")
FACTORY, MAKER = "cacaf262-9370-4615-a13b-9f5539da4c0a", "ec5ec8a9-c395-4314-9c77-54d7a935ff70"
BGR32 = "6fddc324-4e03-4bfe-b185-3d77768dc90e"
MOST = 200_000_000
MARKER = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")


def is_heic(path):
    """Judged by the content, because such photos are often renamed to .jpg."""
    try:
        with open(path, "rb") as file:
            head = file.read(12)
    except OSError:
        return False
    return head[4:8] == b"ftyp" and head[8:12] in BRANDS


def guid(text):
    return (ctypes.c_ubyte*16).from_buffer_copy(UUID(text).bytes_le)


def ask(item, number, kinds=(), *values):
    """Call one function of a Windows object by its place in the object's table."""
    table = ctypes.cast(item, POINTER(POINTER(c_void_p)))[0]
    code = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *kinds)(table[number])(item, *values)
    if code < 0:
        raise OSError(f"Windows error {code & 0xffffffff:08X}")


def read_heic(path):
    ole = ctypes.WinDLL("ole32")
    started = ole.CoInitializeEx(None, 2) in (0, 1)
    made = []

    def new():
        made.append(c_void_p())
        return made[-1]
    try:
        factory, decoder, frame, plain = (new() for _ in range(4))
        if ole.CoCreateInstance(guid(FACTORY), None, 1, guid(MAKER), byref(factory)) < 0:
            raise OSError("Windows Imaging is missing")
        ask(factory, 3, (c_wchar_p, c_void_p, c_uint, c_int, c_void_p), str(Path(path).resolve()), None, 0x80000000, 0, byref(decoder))
        ask(decoder, 13, (c_uint, c_void_p), 0, byref(frame))
        ask(factory, 10, (c_void_p,), byref(plain))
        ask(plain, 8, (c_void_p, c_void_p, c_int, c_void_p, ctypes.c_double, c_int), frame, guid(BGR32), 0, None, 0.0, 0)
        wide, high = c_uint(), c_uint()
        ask(plain, 3, (c_void_p, c_void_p), byref(wide), byref(high))
        if not 0 < wide.value*high.value <= MOST:
            raise ValueError("This photo is too large.")
        image = QImage(wide.value, high.value, QImage.Format.Format_RGB32)
        if image.isNull():
            raise MemoryError
        data = image.bits()
        room = (ctypes.c_ubyte*len(data)).from_buffer(data)
        ask(plain, 7, (c_void_p, c_uint, c_uint, c_void_p), None, image.bytesPerLine(), len(data), room)
        del room, data
        return image
    except OSError as exc:
        # Windows Server may not include the HEIF image extension.
        try:
            import pillow_heif
        except ImportError:
            raise ValueError(NEEDED) from exc
        try:
            picture = pillow_heif.open_heif(str(path))
            width, height = picture.size
            if not 0 < width*height <= MOST:
                raise ValueError("This photo is too large.")
            mode = {"RGB": QImage.Format.Format_RGB888, "RGBA": QImage.Format.Format_RGBA8888}
            return QImage(picture.data, width, height, picture.stride, mode[picture.mode]).copy()
        except (KeyError, OSError, ValueError, RuntimeError) as error:
            raise ValueError(NEEDED) from error
    finally:
        for item in reversed(made):
            if item:
                table = ctypes.cast(item, POINTER(POINTER(c_void_p)))[0]
                ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(table[2])(item)
        if started:
            ole.CoUninitialize()


def read(path):
    """The picture, turned the right way up."""
    if is_heic(path):
        return read_heic(path)
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString())
    return image


def without_details(data):
    """A JPEG without its hidden details, such as the place and time it was taken. The picture itself is not changed."""
    out, at = [data[:2]], 2
    while at+4 <= len(data):
        if data[at] != 0xff:
            raise ValueError("Unusual JPEG")
        kind = data[at+1]
        if kind == 0xff:
            at += 1
            continue
        if kind == 0xd9:
            return b"".join(out)+b"\xff\xd9"
        end = at+2+int.from_bytes(data[at+2:at+4], "big")
        if kind == 0xda:                        # The picture data follows, up to the next marker.
            mark = MARKER.search(data, end)
            if not mark:
                raise ValueError("Incomplete JPEG")
            end = mark.start()
        # Keep only the segments that change how the picture looks: color profile and Adobe color.
        if not (0xe1 <= kind <= 0xef or kind == 0xfe) or kind == 0xee or data[at+4:at+15] == b"ICC_PROFILE":
            out.append(data[at:end])
        at = end
    raise ValueError("Incomplete JPEG")


def packed(path):
    """The picture as it is stored in a PDF. Photos stay JPEG, everything else becomes PNG."""
    image = read(path)
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    heic = is_heic(path)
    if not heic and bytes(reader.format()) != b"jpeg":
        return encoded(image, "PNG", -1)
    if not heic and reader.transformation() == QImageIOHandler.Transformation.TransformationNone:
        try:
            return without_details(Path(path).read_bytes())
        except ValueError:
            pass
    image = QImage(image)
    for key in image.textKeys():
        image.setText(key, "")
    return encoded(image, "JPEG", 93)


def encoded(image, kind, quality):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, kind, quality):
        raise ValueError("The image could not be converted.")
    return bytes(buffer.data())
