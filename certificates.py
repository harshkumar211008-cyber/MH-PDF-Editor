"""Certificate signatures: prove who signed a PDF and show whether it changed afterwards.

Everything happens on this computer. Windows' own list of authorities and the user decide who is trusted.
"""
from base64 import b64decode, b64encode
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from html import escape
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import logging
import subprocess
import warnings

import pymupdf as pdf

warnings.filterwarnings("ignore", category=DeprecationWarning)
for library in ("pyhanko", "pyhanko_certvalidator"):
    logging.getLogger(library).setLevel(logging.CRITICAL+1)     # Results are shown in the window instead.
SCRIPT = Path(__file__).resolve().parent/"assets"/"certificates.ps1"
HASH = "sha256"


def create(path, name, password, email="", organization=""):
    """Make a personal certificate file. Nobody has confirmed the name in it."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    from cryptography.x509.oid import NameOID
    if not name.strip():
        raise ValueError("Enter your name.")
    if len(password) < 4:
        raise ValueError("Choose a certificate password with at least 4 characters.")
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    parts = [x509.NameAttribute(NameOID.COMMON_NAME, name.strip()[:64])]
    if organization.strip():
        parts.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization.strip()[:64]))
    if email.strip():
        parts.append(x509.NameAttribute(NameOID.EMAIL_ADDRESS, email.strip()))
    subject, now = x509.Name(parts), datetime.now(timezone.utc)
    usage = dict.fromkeys(("key_encipherment", "data_encipherment", "key_agreement", "key_cert_sign", "crl_sign", "encipher_only", "decipher_only"), False)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365*5))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, **usage), True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
            .sign(key, hashes.SHA256()))
    data = pkcs12.serialize_key_and_certificates(name.strip().encode(), key, cert, None, BestAvailableEncryption(password.encode()))
    with open(path, "xb") as f:
        f.write(data)
    return Path(path)


def from_file(path, password):
    """Load a .pfx or .p12 certificate file."""
    from cryptography.hazmat.primitives.serialization import pkcs12
    from pyhanko.sign import signers
    data = Path(path).read_bytes()
    try:
        key, cert, _ = pkcs12.load_key_and_certificates(data, password.encode() or None)
    except ValueError:
        raise ValueError("The certificate password is wrong, or this isn’t a certificate file.") from None
    if not key or not cert:
        raise ValueError("This file has no private key, so it can’t sign.")
    signer = signers.SimpleSigner.load_pkcs12_data(data, other_certs=[], passphrase=password.encode() or None)
    if signer is None:
        raise ValueError("This certificate file can’t be used for signing.")
    return usable(signer)


def usable(signer):
    cert, now = signer.signing_cert, datetime.now(timezone.utc)
    if not cert.not_valid_before <= now <= cert.not_valid_after:
        raise ValueError(f"This certificate is not valid today. It is valid from {cert.not_valid_before:%d %b %Y} to {cert.not_valid_after:%d %b %Y}.")
    return signer


def windows_script(*args, timeout=60):
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), *args],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=0x08000000)
    if result.returncode:
        raise ValueError("Windows could not use this certificate. If it is on a USB token, check that the token is plugged in and enter its PIN.")
    return result.stdout.strip()


def windows_list():
    """Certificates in the user's Windows store. A plugged-in signing token adds its own here."""
    from asn1crypto import x509
    found = []
    for item in json.loads(windows_script("-Action", "list"))["certificates"]:
        chain = [x509.Certificate.load(b64decode(c)) for c in item["chain"]]
        found.append(dict(item, chain=chain, name=person(chain[0]), issuer=issuer(chain[0])))
    return found


def windows_signer(item, extra=()):
    """Sign with a certificate whose key stays inside Windows or a token."""
    from pyhanko.sign.signers.pdf_cms import Signer
    from pyhanko_certvalidator.registry import SimpleCertificateStore
    store = SimpleCertificateStore()
    store.register_multiple(item["chain"])

    class WindowsSigner(Signer):
        async def async_sign_raw(self, data, digest_algorithm, dry_run=False):
            if dry_run:
                return bytes((item["key"]+7)//8)
            digest = hashlib.new(digest_algorithm, data).digest()
            return b64decode(windows_script("-Action", "sign", "-Thumbprint", item["thumbprint"], "-Hash", b64encode(digest).decode(),
                                            "-Algorithm", digest_algorithm.upper(), *extra, timeout=180))
    from asn1crypto.algos import SignedDigestAlgorithm
    return usable(WindowsSigner(signing_cert=item["chain"][0], cert_registry=store,
                                signature_mechanism=SignedDigestAlgorithm({"algorithm": "sha256_rsa"})))


def person(cert):
    names = cert.subject.native
    value = names.get("common_name") or names.get("organization_name") or cert.subject.human_friendly
    return value if isinstance(value, str) else ", ".join(value)


def issuer(cert):
    names = cert.issuer.native
    value = names.get("common_name") or names.get("organization_name") or cert.issuer.human_friendly
    return value if isinstance(value, str) else ", ".join(value)


# Signing

def card(width, height, turn, name, when, reason, location):
    """The visible signature, drawn so that it is upright on a turned page."""
    with pdf.open() as source:
        page = source.new_page(width=width, height=height)
        page.draw_rect(page.rect+(.75, .75, -.75, -.75), color=(0, .5, .37), fill=(.97, .99, .98), width=1.2, radius=.08)
        page.draw_rect((1.5, 1.5, 7, height-1.5), color=None, fill=(0, .5, .37), radius=.3)
        lines = [f"<div style='font-size:7px;color:#4a6b62'>Digitally signed by</div><div style='font-size:12px;font-weight:bold'>{escape(name)}</div>",
                 f"<div style='font-size:7px;color:#4a6b62'>{when:%d %b %Y, %H:%M} {escape(when.strftime('%z')[:3]+':'+when.strftime('%z')[3:])}</div>"]
        note = " · ".join(x for x in (reason, location) if x)
        if note:
            lines.append(f"<div style='font-size:7px;color:#4a6b62'>{escape(note)}</div>")
        page.insert_htmlbox((13, 5, width-5, height-4), "".join(lines), css="body{margin:0;font-family:sans-serif;color:#10201c;line-height:1.25}")
        if not turn:
            return source.tobytes()
        with pdf.open() as turned:
            size = (height, width) if turn in (90, 270) else (width, height)
            target = turned.new_page(width=size[0], height=size[1])
            target.show_pdf_page(target.rect, source, 0, rotate=turn)
            return turned.tobytes()


CARD = 190, 58


def place(page, position):
    """A displayed box for the visible signature."""
    width, height = min(CARD[0], page.rect.width-40), min(CARD[1], page.rect.height-30)
    x = 28 if "left" in position else page.rect.width-width-28 if "right" in position else (page.rect.width-width)/2
    y = 28 if "Top" in position else page.rect.height-height-28
    return pdf.Rect(x, y, x+width, y+height)


def sign(data, signer, page=None, box=None, reason="", location="", password=None, final=False):
    """Return the signed PDF. It is added to the end of the file, so earlier signatures stay valid."""
    from pyhanko.pdf_utils.content import ImportedPdfPage
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.layout import SimpleBoxLayoutRule, AxisAlignment, Margins
    from pyhanko.pdf_utils.misc import PdfError
    from pyhanko.sign import fields, signers
    from pyhanko.sign.general import SigningError
    from pyhanko.stamp import StaticStampStyle
    when, name = datetime.now().astimezone(), person(signer.signing_cert)
    style, spot, number, folder = None, None, 0, TemporaryDirectory()
    with pdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass and not doc.authenticate(str(password or "")):
            raise ValueError("The PDF password is needed before signing.")
        used = {w.field_name for p in doc for w in p.widgets()} if doc.is_form_pdf else set()
        if box is not None:
            number, target = page, doc[page]
            # Worked out from the page boxes, because the ready-made matrix is wrong for turned and cropped pages.
            area = (pdf.Rect(box)*target.derotation_matrix).normalize()
            left, top = target.cropbox.x0, target.mediabox.y1-target.cropbox.y0
            real = pdf.Rect(left+area.x0, top-area.y1, left+area.x1, top-area.y0)
            spot = tuple(round(v, 2) for v in real)
            art = Path(folder.name)/"card.pdf"
            art.write_bytes(card(box.width, box.height, target.rotation, name, when, reason, location))
            style = StaticStampStyle(border_width=0, background=ImportedPdfPage(str(art)),
                                     background_layout=SimpleBoxLayoutRule(AxisAlignment.ALIGN_MID, AxisAlignment.ALIGN_MID, Margins(0, 0, 0, 0)))
    field = next(f"Signature{n}" for n in range(1, 10000) if f"Signature{n}" not in used)
    try:
        writer = IncrementalPdfFileWriter(BytesIO(data), strict=False)
        if writer.prev.encrypted:
            writer.encrypt(str(password))
            if not hasattr(writer._encrypt, "idnum"):
                # This app stores the lock inside the trailer. pyHanko expects a numbered object, and 0 is never used.
                writer._encrypt.idnum = 0
        meta = signers.PdfSignatureMetadata(field_name=field, md_algorithm=HASH, reason=reason or None, location=location or None, name=name,
                                            subfilter=fields.SigSeedSubFilter.PADES, certify=final,
                                            docmdp_permissions=fields.MDPPerm.NO_CHANGES if final else fields.MDPPerm.FILL_FORMS)
        output = signers.PdfSigner(meta, signer=signer, stamp_style=style,
                                   new_field_spec=fields.SigFieldSpec(field, on_page=number, box=spot)).sign_pdf(writer)
    except (PdfError, SigningError) as exc:
        if any(word in str(exc).lower() for word in ("forbid", "certif", "docmdp", "lock")):
            raise ValueError("An earlier signature does not allow another signature or change in this file.") from exc
        raise ValueError(f"This PDF could not be signed: {exc}") from exc
    finally:
        folder.cleanup()
    result = output.getvalue()
    if final_status(check(result, password)[-1]) != "good":
        raise ValueError("The new signature could not be verified, so nothing was saved.")
    return result


# Checking

@lru_cache(maxsize=1)
def authorities():
    """Root and intermediate certificates that Windows trusts or knows."""
    import ssl
    from asn1crypto import x509
    roots, others = [], []
    for store, target in (("ROOT", roots), ("CA", others)):
        try:
            for data, kind, _ in ssl.enum_certificates(store):
                if kind == "x509_asn":
                    try:
                        cert = x509.Certificate.load(data)
                        cert.subject.native, cert.public_key.algorithm
                        target.append(cert)
                    except Exception:
                        continue
        except OSError:
            continue
    return roots, others


# People the user trusts. Their certificates are kept in the Data folder.

def remember(folder, der, mine=False):
    """Trust the person with this certificate from now on."""
    from asn1crypto import x509
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    name = "".join(c for c in person(x509.Certificate.load(der)) if c.isalnum() or c in " -_").strip()[:50] or "Signer"
    path = folder/f"{name} {hashlib.sha256(der).hexdigest()[:12]}{'.mine' if mine else ''}.cer"
    if not any(old == der for old, _ in known(folder)):
        path.write_bytes(der)


def forget(folder, der):
    for path in Path(folder).glob("*.cer"):
        if path.read_bytes() == der:
            path.unlink()


def known(folder):
    """[(certificate, whether it is the user's own)]"""
    found = []
    for path in sorted(Path(folder).glob("*.cer")) if folder and Path(folder).is_dir() else []:
        try:
            found.append((path.read_bytes(), path.name.endswith(".mine.cer")))
        except OSError:
            continue
    return found


def check(data, password=None, folder=None):
    """Describe each signature in the file, oldest first. folder holds the certificates of people the user trusts."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.diff_analysis import ModificationLevel
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko.sign.validation.settings import KeyUsageConstraints
    from pyhanko.sign.validation.status import SignatureCoverageLevel
    from pyhanko_certvalidator import ValidationContext
    reader = PdfFileReader(BytesIO(data), strict=False)
    if reader.encrypted:
        reader.decrypt(str(password or ""))
    roots, others = authorities()
    friends = dict(known(folder))
    results = []
    for signature in reader.embedded_regular_signatures:
        item = dict(field=signature.field_name, name="Unknown", issuer="", time=None, reason="", location="", problem="",
                    whole=False, sound=False, changed=True, trusted=False, own=False, expired=False, by="", future=False, weak=False, der=b"")
        results.append(item)
        try:
            cert = signature.signer_cert
            der = cert.dump()
            item.update(name=person(cert), issuer=issuer(cert), own=cert.subject == cert.issuer, der=der,
                        starts=cert.not_valid_before, expires=cert.not_valid_after,
                        serial=format(cert.serial_number,"X"), digest=signature.md_algorithm.upper(),
                        reason=str(signature.sig_object.get("/Reason", "")),
                        location=str(signature.sig_object.get("/Location", "")), time=signature.self_reported_timestamp)
            usage = KeyUsageConstraints(key_usage={"digital_signature", "non_repudiation"}, match_all_key_usages=False)
            context = ValidationContext(trust_roots=roots, other_certs=others, allow_fetching=False)
            status = validate_pdf_signature(signature, context, key_usage_settings=usage)
            now = datetime.now(timezone.utc)
            item["expired"] = cert.not_valid_after < now
            item["future"] = cert.not_valid_before > now
            item["coverage"] = status.coverage.name if status.coverage else "UNKNOWN"
            item["sound"] = bool(status.intact and status.valid)
            item["whole"] = status.coverage == SignatureCoverageLevel.ENTIRE_FILE
            item["weak"] = str(getattr(signature, "md_algorithm", "")).lower() in ("md5", "sha1")
            later = status.modification_level
            item["changed"] = not (item["whole"] or status.coverage == SignatureCoverageLevel.ENTIRE_REVISION and status.docmdp_ok
                                   and later is not None and later <= ModificationLevel.FORM_FILLING)
            item["trusted"] = bool(status.trusted)
            # A signer-reported clock is not independent evidence of validity.
            if item["trusted"]:
                item["by"] = "windows"
            elif item["sound"] and der in friends:
                item.update(trusted=True, by="mine" if friends[der] else "you")
        except Exception as exc:
            item["problem"] = str(exc) or type(exc).__name__
    return results


def final_status(item):
    """good, changed or broken."""
    if item["problem"] or not item["sound"]:
        return "broken"
    return "changed" if item["changed"] else "good"


VERDICTS = {"expired": "Certificate expired", "future": "Certificate not yet valid", "valid": "Signature valid", "unconfirmed": "Signer not confirmed", "changed": "Changed after signing", "broken": "Signature not valid"}


def verdict(item):
    """Integrity and later changes take priority over certificate warnings."""
    status = final_status(item)
    if status != "good":
        return status
    if item["expired"]:
        return "expired"
    if item["future"]:
        return "future"
    return "valid" if item["trusted"] and not item["weak"] else "unconfirmed"


def summary(results):
    """(worst verdict, headline, one sentence) for the whole file."""
    order = ["broken", "changed", "expired", "future", "unconfirmed", "valid"]
    all_ = [verdict(item) for item in results]
    worst = min(all_, key=order.index)
    if len(results) > 1:
        names = ", ".join(dict.fromkeys(item["name"] for item in results))
        good = all_.count("valid")
        title = f"All {len(results)} signatures valid" if good == len(results) else VERDICTS[worst]
        return worst, title, f"Signed by {names}." if good == len(results) else f"{good} of {len(results)} signatures are fully valid. Signed by {names}."
    item, day = results[0], ""
    if item["time"]:
        when = item["time"].astimezone()
        day = f" on {when.day} {when:%b %Y}"
    return worst, VERDICTS[worst], {
        "expired": f"The signed content is intact. The certificate for {item['name']} has expired.",
        "future": f"The signed content is intact. The certificate for {item['name']} is not active yet.",
        "valid": f"Signed by {item['name']}{day}. The signed content is intact.",
        "unconfirmed": f"Nothing changed since {item['name']} signed it{day}, but this computer can’t confirm who that is.",
        "changed": f"{item['name']} signed this file{day}, but it was edited afterwards.",
        "broken": f"The content was altered after {item['name']} signed it, or the signature is damaged." if item["name"] != "Unknown" else "The signature is damaged or of an unknown kind."}[worst]


def explain(item):
    """Plain sentences for one signature: (headline, details)."""
    status, result = final_status(item), verdict(item)
    lines = []
    if status == "good":
        lines.append("Nothing changed since it was signed." if item["whole"] else "The signed content is unchanged. Only form answers or further signatures were added later.")
    elif status == "changed":
        lines.append("The file was edited after this signature. Ask the signer for the original.")
    else:
        lines.append("The signed content was altered, or the signature is damaged.")
    if status != "broken":
        if item["by"] == "windows":
            lines.append(f"Identity confirmed by {item['issuer']}, an authority Windows trusts.")
        elif item["by"] == "mine":
            lines.append("This is your own certificate. On other computers the name shows as not confirmed until people there choose to trust it."
                         if item["own"] else "You have signed with this certificate yourself.")
        elif item["by"] == "you":
            lines.append("You chose to trust this signer.")
        elif item["own"]:
            lines.append("The signer made this certificate themselves, so nobody has confirmed the name.")
        else:
            lines.append(f"Issued by {item['issuer']}. The current check could not confirm the certificate chain.")
        if item["expired"]:
            lines.append("The certificate has expired. The reported signing time alone cannot establish validity at signing.")
        elif item["future"]:
            lines.append("The certificate is not yet valid on this computer's clock.")
        if item["weak"]:
            lines.append("It uses an old method (SHA-1) that can be forged, so it doesn’t count as valid.")
    if item.get("starts"):
        start, end = item["starts"], item["expires"]
        lines.append(f"Certificate period (UTC)  {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M}")
        if item["time"] and not start <= item["time"] <= end:
            lines.append("The reported signing time is outside the certificate period.")
        if item.get("coverage"):
            coverage = {"ENTIRE_FILE": "Entire file", "ENTIRE_REVISION": "Earlier revision"}.get(item["coverage"], "Partial or unknown")
            lines.append(f"Coverage  {coverage}  /  Digest  {item['digest']}")
        lines.append(f"Certificate serial  {item['serial']}")
    if item["time"]:
        lines.append(f"Signed {item['time'].astimezone():%d %b %Y, %H:%M}, according to the signer’s computer.")
    note = " · ".join(x for x in (item["reason"], item["location"]) if x)
    if note:
        lines.append(note)
    return VERDICTS[result], lines


def fingerprint(der):
    code = hashlib.sha256(der).hexdigest().upper()
    return " ".join(code[n:n+4] for n in range(0, len(code), 4))
