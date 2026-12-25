"""Signed files say by themselves whether the signature is valid."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import patch
import shutil
import unittest

import pymupdf as pdf
from PySide6.QtTest import QTest

import certificates
import trust
from test_easy import LEFT, EasyTests

NOW = datetime.now(timezone.utc)


def certificate(name, by=None, authority=False, start=NOW-timedelta(days=30), end=NOW+timedelta(days=300)):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(65537, 2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    usage = dict.fromkeys(("key_encipherment", "data_encipherment", "key_agreement", "encipher_only", "decipher_only"), False)
    made = (x509.CertificateBuilder().subject_name(subject).issuer_name(by[0].subject if by else subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(start).not_valid_after(end)
            .add_extension(x509.BasicConstraints(authority, None), True)
            .add_extension(x509.KeyUsage(digital_signature=not authority, content_commitment=not authority, key_cert_sign=authority, crl_sign=authority, **usage), True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False))
    if by:
        made = made.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(by[1].public_key()), False)
    return made.sign(by[1] if by else key, hashes.SHA256()), key


def native(pair):
    from asn1crypto import x509
    from cryptography.hazmat.primitives.serialization import Encoding
    return x509.Certificate.load(pair[0].public_bytes(Encoding.DER))


def signed(pair, chain=(), method="sha256", when=None, box=(60, 600, 260, 670), data=None):
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    if data is None:
        with pdf.open() as doc:
            doc.new_page().insert_text((60, 60), "Agreement between two people")
            data = doc.tobytes()
    store = pkcs12.serialize_key_and_certificates(b"x", pair[1], pair[0], [c[0] for c in chain], BestAvailableEncryption(b"pass"))
    signer, out = signers.SimpleSigner.load_pkcs12_data(store, other_certs=[], passphrase=b"pass"), BytesIO()
    number = data.count(b"/ByteRange")
    meta = signers.PdfSignatureMetadata(field_name=f"S{number}", md_algorithm=method)
    clock = patch("pyhanko.sign.signers.pdf_signer.datetime") if when else None
    if clock:
        fake = clock.start()
        fake.now.side_effect = lambda tz=None: when
    try:
        signers.PdfSigner(meta, signer=signer, new_field_spec=fields.SigFieldSpec(f"S{number}", box=box)).sign_pdf(
            IncrementalPdfFileWriter(BytesIO(data)), output=out)
    finally:
        if clock:
            clock.stop()
    return out.getvalue()


class VerifyTests(EasyTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.root_ca = certificate("Test Root CA", authority=True, start=NOW-timedelta(days=2000))
        cls.office = certificate("Test Issuing CA", cls.root_ca, True, NOW-timedelta(days=1500))
        cls.asha = certificate("Asha Verma", cls.office)
        cls.old = certificate("Old Signer", cls.office, start=NOW-timedelta(days=900), end=NOW-timedelta(days=5))
        cls.chain = (cls.office, cls.root_ca)

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.w.trusted_folder(), ignore_errors=True)

    def known_root(self):
        roots, others = certificates.authorities()
        return patch("certificates.authorities", lambda: (roots+[native(self.root_ca)], others))

    def result(self, data, folder=None):
        item, = certificates.check(data, folder=folder)
        return certificates.verdict(item), " ".join(certificates.explain(item)[1]), item

    def test_verdicts(self):
        data = signed(self.asha, self.chain)
        self.assertEqual(self.result(data)[0], "unconfirmed")
        with self.known_root():
            kind, text, _ = self.result(data)
            self.assertEqual(kind, "valid")
            self.assertIn("confirmed by Test Issuing CA", text)
            self.assertEqual(certificates.summary(certificates.check(data))[:2], ("valid", "Signature valid"))
            damaged = data.replace(b"/MediaBox", b"/MediaBax", 1)
            self.assertNotEqual(damaged, data)
            self.assertEqual(self.result(damaged)[0], "broken")
            with pdf.open("pdf", data) as doc:
                path = self.root/"c.pdf"
                path.write_bytes(data)
            with pdf.open(path) as doc:
                doc[0].insert_text((60, 300), "added later")
                doc.saveIncr()
            self.assertEqual(self.result(path.read_bytes())[0], "changed")
            kind, text, _ = self.result(signed(self.asha, self.chain, "sha1"))
            self.assertEqual(kind, "unconfirmed")
            self.assertIn("SHA-1", text)

    def test_expired_date_and_unverified_signer_clock(self):
        during = signed(self.old, self.chain, when=NOW-timedelta(days=100))
        with self.known_root():
            kind, text, item = self.result(during)
            self.assertEqual(kind, "expired")
            self.assertIn("reported signing time alone", text)
            self.assertTrue(item["sound"])
            kind, text, _ = self.result(signed(self.old,self.chain))
            self.assertEqual(kind, "expired")
            self.assertIn("outside the certificate period", text)
        self.assertEqual(self.result(during)[0],"expired")

    def test_future_or_expired_local_trust_cannot_clear_dates(self):
        future = certificate("Upcoming",self.office,start=NOW+timedelta(days=2))
        folder = self.root/"test-trust"
        for signer, expected in [(future,"future"), (self.old,"expired")]:
            data = signed(signer,self.chain)
            certificates.remember(folder, self.result(data)[2]["der"])
            self.assertEqual(self.result(data,folder)[0],expected)
            damaged = data.replace(b"/MediaBox", b"/MediaBax", 1)
            self.assertEqual(self.result(damaged,folder)[0],"broken")

    def test_expired_warning_on_screen_and_in_report(self):
        path = self.root/"expired.pdf"
        path.write_bytes(signed(self.old,self.chain,when=NOW-timedelta(days=90)))
        with self.known_root():
            self.w.open_path(path)
            self.wait()
            self.assertEqual(self.w.signature_bar.title.text(),"Certificate expired")
            self.w.canvas.repaint()
            report = trust.validation_report(path.name,self.w.current.signatures)
            for value in ("Certificate expired","Certificate period (UTC)","Entire file","SHA256","Certificate serial"):
                self.assertIn(value,report)

    def test_trust_is_for_one_certificate(self):
        folder = self.root/"trusted"
        data, twin = signed(self.asha, self.chain), signed(certificate("Asha Verma", self.office), self.chain)
        certificates.remember(folder, self.result(data)[2]["der"])
        kind, text, _ = self.result(data, folder)
        self.assertEqual(kind, "valid")
        self.assertIn("You chose", text)
        self.assertEqual(self.result(twin, folder)[0], "unconfirmed", "the same name with another certificate is somebody else")
        damaged = data.replace(b"/MediaBox", b"/MediaBax", 1)
        self.assertEqual(self.result(damaged, folder)[0], "broken")
        certificates.forget(folder, self.result(data)[2]["der"])
        self.assertEqual(self.result(data, folder)[0], "unconfirmed")

    def test_two_signatures_show_the_worst(self):
        both = signed(certificate("Self Made"), data=signed(self.asha, self.chain), box=(300, 600, 500, 670))
        with self.known_root():
            results = certificates.check(both)
            self.assertEqual([certificates.verdict(r) for r in results], ["valid", "unconfirmed"])
            kind, title, text = certificates.summary(results)
            self.assertEqual((kind, title), ("unconfirmed", "Signer not confirmed"))
            self.assertIn("1 of 2", text)

    def wait(self):
        for _ in range(100):
            QTest.qWait(50)
            if not self.w.current.checking:
                return
        self.fail("the check did not finish")

    def test_bar_mark_and_trust_in_the_app(self):
        path = self.root/"signed.pdf"
        path.write_bytes(signed(self.asha, self.chain))
        self.w.open_path(path)
        self.wait()
        bar = self.w.signature_bar
        self.assertTrue(bar.isVisibleTo(self.w))
        self.assertEqual(bar.title.text(), "Signer not confirmed")
        xref, = self.w.current.signature_names
        box = next(f[1] for f in self.w.canvas.details(0)["fields"] if f[0] == xref)
        self.w.canvas.repaint()
        steps = []
        def look(dialog):
            steps.append(dialog.titles[0])
            if len(steps) == 1:
                dialog.choices[0].click()
            return 0
        with patch.object(trust.SignaturesDialog, "exec", look), patch.object(trust.TrustDialog, "exec", lambda d: self.assertFalse(d.ok.isDefault()) or 1):
            QTest.mouseClick(self.w.canvas, LEFT, pos=self.at((box.x0+box.x1)/2, (box.y0+box.y1)/2))
        self.assertEqual(steps, ["Signer not confirmed", "Signature valid"])
        self.wait()
        self.assertEqual(bar.title.text(), "Signature valid")
        self.assertIsNotNone(self.w.signature_at(xref))
        # Changing the page must not keep the green mark.
        self.w.change(lambda: self.w.doc.pdf[0].insert_text((60, 300), "more"))
        self.assertIsNone(self.w.signature_at(xref))
        self.assertIn("unsaved changes", bar.text.text())
        with patch("main.QMessageBox.question", return_value=trust.QMessageBox.StandardButton.Yes):
            self.assertTrue(self.w.save())
        self.wait()
        self.assertNotEqual(bar.title.text(), "Signature valid")

    def test_report_for_saved_bytes_and_dirty_banner(self):
        import hashlib
        path = self.root/"example.pdf"
        data = signed(self.asha, self.chain)
        path.write_bytes(data)
        report = self.root/"check.txt"
        def export(dialog):
            dialog.export.click()
            return 0
        with self.known_root():
            self.w.open_path(path)
            self.wait()
            self.assertEqual(self.w.signature_bar.title.text(), "Signature valid")
            self.w.change(lambda: self.w.doc.pdf[0].insert_text((50,100),"Draft"))
            self.assertEqual(self.w.signature_bar.title.text(), "Saved copy verified")
            with patch.object(trust.SignaturesDialog,"exec",export), patch.object(
                    trust.QFileDialog,"getSaveFileName",return_value=(str(report),"")):
                self.w.check_signatures()
        text = report.read_text(encoding="utf-8-sig")
        for expected in ("Signature valid", "Asha Verma", "Unsaved changes", "revocation",
                         "Certificate SHA-256", hashlib.sha256(data).hexdigest()):
            self.assertIn(expected, text)
        self.assertEqual(path.read_bytes(),data)
        self.w.travel()

    def test_failed_auto_check_can_be_retried(self):
        path = self.root/"retry.pdf"
        path.write_bytes(signed(self.asha, self.chain))
        with patch.object(certificates,"check",side_effect=ValueError("Test failure")):
            self.w.open_path(path)
            self.wait()
        self.assertTrue(self.w.signature_bar.isVisibleTo(self.w))
        self.assertEqual(self.w.signature_bar.title.text(),"Check incomplete")
        with patch.object(trust.SignaturesDialog,"exec",return_value=0):
            self.w.check_signatures()
        self.assertEqual(self.w.signature_bar.title.text(),"Signer not confirmed")

    def test_batch_check_and_export(self):
        data = signed(self.asha,self.chain)
        paths = []
        with pdf.open() as doc:
            doc.new_page()
            blank = doc.tobytes()
            locked = doc.tobytes(encryption=pdf.PDF_ENCRYPT_AES_256,owner_pw="demo",user_pw="demo")
        for name,blob in [("valid",data),("expired",signed(self.old,self.chain)),
                          ("broken",data.replace(b"/MediaBox", b"/MediaBax",1)),
                          ("unsigned",blank),("locked",locked),("error",b"sample")]:
            path = self.root/(name+".pdf")
            path.write_bytes(blob)
            paths.append(path)
        with self.known_root():
            self.assertIsNone(trust.batch_report(paths,None,lambda n,name: False))
            results = certificates.check(data)
            window = trust.SignaturesDialog(self.w,"valid.pdf",results)
            saved = self.root/"summary.txt"
            def review(dialog):
                from PySide6.QtWidgets import QPlainTextEdit
                text = dialog.findChild(QPlainTextEdit).toPlainText()
                self.assertTrue(window.write_report(dialog,"summary.txt",text))
                return 0
            with patch.object(trust.QFileDialog,"getOpenFileNames",return_value=(list(map(str,paths)),"")), \
                    patch.object(trust.QFileDialog,"getSaveFileName",return_value=(str(saved),"")), \
                    patch.object(trust.QDialog,"exec",review):
                window.check_batch()
        report = saved.read_text(encoding="utf-8-sig")
        for label in ("Signature valid","Certificate expired","Signature not valid","No certificate signatures",
                      "Password required","Check incomplete"):
            self.assertIn(label,report)
        self.assertEqual(paths[0].read_bytes(),data)

    def test_external_replacement_clears_verdict_and_preserves_draft(self):
        path = self.root/"replace.pdf"
        original = signed(self.asha,self.chain)
        path.write_bytes(original)
        w = self.w
        with self.known_root():
            self.assertTrue(w.open_path(path))
            self.wait()
            self.assertEqual(w.signature_bar.title.text(),"Signature valid")
            xref, = w.current.signature_names
            w.change(lambda: w.doc.pdf[0].insert_text((50,300),"Pending draft"))
            w.signature_bar.dismiss()
            path.write_bytes(signed(self.old,self.chain))
            QTest.qWait(1800)
            self.assertTrue(w.signature_bar.isVisibleTo(w))
            self.assertEqual(w.signature_bar.title.text(),"File changed on disk")
            self.assertIsNone(w.signature_at(xref))
            self.assertTrue(w.doc.dirty)
            self.assertTrue(w.doc.pdf[0].search_for("Pending draft"))
            with patch.object(trust.SignaturesDialog, "exec",return_value=0) as dialog:
                w.check_signatures()
                dialog.assert_not_called()
            path.write_bytes(original)
            with patch.object(trust.SignaturesDialog, "exec",return_value=0):
                w.check_signatures()
            self.assertEqual(w.signature_bar.title.text(),"Saved copy verified")

    def test_manual_check_detects_same_size_replacement(self):
        import os
        path = self.root/"same-size.pdf"
        data = signed(self.asha,self.chain)
        path.write_bytes(data)
        with self.known_root():
            self.w.open_path(path)
            self.wait()
            info = path.stat()
            replacement = data.replace(b"/MediaBox",b"/MediaBax",1)
            self.assertNotEqual(data,replacement)
            path.write_bytes(replacement)
            os.utime(path,ns=(info.st_atime_ns,info.st_mtime_ns))
            with patch.object(trust.SignaturesDialog, "exec",return_value=0) as dialog:
                self.w.check_signatures()
                dialog.assert_not_called()
            self.assertEqual(self.w.signature_bar.title.text(),"File changed on disk")
            self.assertIsNone(self.w.current.signatures)

    def test_late_signature_result_cannot_restore_old_banner(self):
        path = self.root/"late.pdf"
        path.write_bytes(signed(self.asha,self.chain))
        with self.known_root():
            self.assertTrue(self.w.open_path(path))
            session = self.w.current
            # Hold the UI thread until the worker finishes but before its
            # result is applied. Change only this generated fixture.
            session.checking.result(timeout=10)
            path.write_bytes(path.read_bytes()+b"\n% later revision\n")
            self.w.collect_signatures()
            self.assertIsNone(session.signatures)
            self.assertTrue(session.signature_stale)
            self.assertEqual(self.w.signature_bar.title.text(),"File changed on disk")

    def test_missing_signed_file_keeps_open_page(self):
        path = self.root/"temporary.pdf"
        path.write_bytes(signed(self.asha,self.chain))
        self.assertTrue(self.w.open_path(path))
        self.wait()
        path.rename(self.root/"moved.pdf")
        self.w.monitor_signatures()
        self.assertTrue(self.w.current.signature_stale)
        self.assertIsNone(self.w.current.signatures)
        self.assertTrue(self.w.doc.pdf[0].search_for("Agreement"))
        self.w.check_signatures()
        self.assertIsNone(self.w.current.signatures)

    def test_signature_bar_wraps_at_narrow_width(self):
        path = self.root/"width.pdf"
        path.write_bytes(signed(self.asha,self.chain))
        with self.known_root():
            self.w.open_path(path)
            self.wait()
            self.w.resize(890,700)
            self.w.change(lambda: self.w.doc.pdf[0].insert_text((50,300),"Unsaved words"))
            QTest.qWait(100)
            message = self.w.signature_bar.text
            self.assertTrue(message.wordWrap())
            self.assertGreaterEqual(message.height(), message.heightForWidth(message.width()))
            self.assertIn("unsaved changes",message.text())

    def test_unsigned_file_has_no_bar(self):
        self.open()
        self.assertFalse(self.w.signature_bar.isVisibleTo(self.w))
        self.assertIsNone(self.w.current.checking)

    def test_bar_belongs_to_its_tab_and_can_be_closed(self):
        path = self.root/"signed.pdf"
        path.write_bytes(signed(self.asha, self.chain))
        self.w.open_path(path)
        first = self.w.current
        self.wait()
        self.open()
        self.assertFalse(self.w.signature_bar.isVisibleTo(self.w))
        self.w.activate(first)
        self.assertTrue(self.w.signature_bar.isVisibleTo(self.w))
        self.w.signature_bar.dismiss()
        self.w.show_state()
        self.assertFalse(self.w.signature_bar.isVisibleTo(self.w))


# Do not run the inherited everyday tests a second time.
for name in dir(EasyTests):
    if name.startswith("test_") and name not in vars(VerifyTests):
        setattr(VerifyTests, name, None)
del EasyTests

if __name__ == "__main__":
    unittest.main()
