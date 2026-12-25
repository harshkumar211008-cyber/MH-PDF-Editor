"""Passwords and reader limits for protected PDFs."""
import pymupdf as pdf

PRINT = pdf.PDF_PERM_PRINT | pdf.PDF_PERM_PRINT_HQ
COPY = pdf.PDF_PERM_COPY
EDIT = pdf.PDF_PERM_MODIFY | pdf.PDF_PERM_ANNOTATE | pdf.PDF_PERM_FORM | pdf.PDF_PERM_ASSEMBLE
FULL = PRINT | COPY | EDIT | pdf.PDF_PERM_ACCESSIBILITY


class Password(str):
    """The password that gives full access, plus what other readers may do.

    opening: the password for opening the file, "" when none is needed, None when it isn't known.
    allowed: the permissions of someone who opens it that way.
    """
    opening = None
    allowed = FULL

    def __new__(cls, full, opening=None, allowed=FULL):
        value = super().__new__(cls, full)
        value.opening, value.allowed = opening, allowed | pdf.PDF_PERM_ACCESSIBILITY
        return value

    @property
    def limited(self):
        return self.allowed & FULL != FULL


def check(password):
    if not password.strip() or len(password.encode("utf-8")) > 40 or "\0" in password:
        raise ValueError("Use a nonblank password up to 40 UTF-8 bytes.")


def options(password):
    """Save options for a protected PDF."""
    if not password:
        return {}
    opening = getattr(password, "opening", password)
    # An unknown opening password falls back to the full one, which never makes the file easier to open.
    opening = str(password) if opening is None else opening
    check(password)
    if opening:
        check(opening)
    elif not password.limited:
        raise ValueError("Choose a password for opening the PDF.")
    return dict(encryption=pdf.PDF_ENCRYPT_AES_256, owner_pw=str(password), user_pw=opening,
                permissions=getattr(password, "allowed", FULL))


def describe(doc, password):
    """What protects a PDF that was just opened with full access."""
    if not password:
        return password
    allowed = FULL
    kind, value = doc.xref_get_key(-1, "Encrypt")
    if kind == "xref":
        kind, value = doc.xref_get_key(int(value.split()[0]), "P")
    elif kind == "dict":
        kind, value = doc.xref_get_key(-1, "Encrypt/P")
    if kind == "int":
        allowed = int(value) & FULL
    blank = bool(doc.authenticate("") & 2)
    access = doc.authenticate(password)
    if allowed == FULL and access & 2:
        return password
    return Password(password, "" if blank else None, allowed)


def opens(path, password):
    """True when a password opens the file."""
    with pdf.open(path) as doc:
        return bool(doc.authenticate(password) & 2)
