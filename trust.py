"""Windows for certificate signatures and for comparing two PDFs."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import time
import hashlib
import uuid

import pymupdf as pdf
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame,
    QLineEdit, QMessageBox, QProgressDialog, QScrollArea, QSizePolicy, QSpinBox, QWidget)

import certificates
import theme
from document import write_copy
from protection import Password
from widgets import INK, MUTED, button, hbox, icon, label, rule, vbox

SECRET = QLineEdit.EchoMode.Password
PLACES = ["Bottom right", "Bottom left", "Bottom center", "Top right", "Top left"]


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def wrapped(text, size=13, color=MUTED, weight=400):
    item = label(text, size, color, weight)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    return item


def patient(action):
    """Run slow work beside the window, so it stays alive. A token may be asking for its PIN."""
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(action)
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        try:
            while not job.done():
                QApplication.processEvents()
                time.sleep(.015)
        finally:
            QApplication.restoreOverrideCursor()
        return job.result()


class Form(QDialog):
    """Title, explanation, fields and two buttons."""
    def __init__(self, parent, title, tip, action, glyph, width=500):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        col = vbox(self, (24, 20, 24, 18), 12)
        col.addWidget(label(title, 21, INK, 600))
        col.addWidget(wrapped(tip))
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(18)
        self.form.setVerticalSpacing(10)
        col.addLayout(self.form)
        self.note = wrapped("", 13, "#b3261e")
        self.note.hide()
        col.addWidget(self.note)
        row = hbox(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel", None, self.reject))
        self.ok = button(action, glyph, self.accept, style="primary")
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        col.addLayout(row)

    def line(self, title, hint="", secret=False):
        field = QLineEdit()
        field.setPlaceholderText(hint)
        field.setAccessibleName(title)
        field.setMinimumHeight(34)
        if secret:
            field.setEchoMode(SECRET)
        self.form.addRow(title, field)
        return field

    def problem(self, text):
        self.note.setText(str(text))
        self.note.show()


class CreateDialog(Form):
    def __init__(self, parent, folder):
        super().__init__(parent, "Create my certificate", "It proves that a file hasn’t changed since you signed it. Others will see that nobody has "
                         "confirmed your name. For legal signing, use a certificate from a licensed authority.", "Create", "Check")
        self.folder, self.path = folder, None
        self.name = self.line("Your name")
        self.organization = self.line("Organization", "Optional")
        self.email = self.line("Email", "Optional. Anyone who gets the file can see it")
        self.password = self.line("Password", "You need it each time you sign", True)
        self.again = self.line("Password again", "", True)

    def accept(self):
        if self.password.text() != self.again.text():
            return self.problem("Passwords don’t match.")
        name = "".join(c for c in self.name.text().strip() if c.isalnum() or c in " -_").strip() or "Certificate"
        path, number = self.folder/f"{name}.pfx", 2
        while path.exists():
            path, number = self.folder/f"{name} {number}.pfx", number+1
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.path = patient(lambda: certificates.create(path, self.name.text(), self.password.text(), self.email.text(), self.organization.text()))
        except Exception as exc:
            return self.problem(exc)
        super().accept()


class CertificateDialog(Form):
    """Choose a certificate and how the signature looks."""
    def __init__(self, window, folder, windows=None):
        super().__init__(window, "Sign with a certificate", "A signed copy is saved. Readers can then see who signed and whether the file changed afterwards.",
                         "Sign and save as…", "ShieldCheck", 540)
        self.win, self.folder, self.signer = window, folder, None
        self.source = QComboBox()
        self.source.setMinimumHeight(34)
        self.source.setAccessibleName("Certificate")
        self.form.addRow("Certificate", self.source)
        row = hbox(gap=8)
        row.addWidget(button("Create mine…", "Plus", self.create, "Make a personal certificate", "outline"))
        row.addWidget(button("Choose a file…", "FolderOpen", self.pick, "Use a .pfx or .p12 file", "outline"))
        row.addStretch()
        self.form.addRow("", row)
        self.password = self.line("Certificate password", "", True)
        self.visible = QCheckBox("Show the signature on the page")
        self.visible.setChecked(True)
        self.form.addRow("", self.visible)
        spot = QWidget()
        row = hbox(spot, (0, 0, 0, 0), 8)
        self.page = QSpinBox()
        self.page.setRange(1, len(window.doc.pdf))
        self.page.setValue(window.doc.index+1)
        self.page.setPrefix("Page ")
        self.position = QComboBox()
        self.position.addItems(PLACES)
        for item in (self.page, self.position):
            item.setMinimumHeight(34)
            row.addWidget(item, 1)
        self.visible.toggled.connect(spot.setEnabled)
        self.form.addRow("Place", spot)
        self.reason = self.line("Reason", "Optional, for example: I approve this document")
        self.location = self.line("Location", "Optional")
        self.final = QCheckBox("Allow no changes after signing")
        self.final.setToolTip("Any later change, even another signature, will show as a problem")
        self.form.addRow("", self.final)
        self.source.currentIndexChanged.connect(self.show_password)
        for path in sorted(folder.glob("*.pfx")) if folder.is_dir() else []:
            self.source.addItem(path.stem, path)
        last = window.settings.value("certificateFile", "")
        if last and Path(last).exists() and Path(last).parent != folder:
            self.source.addItem(Path(last).name, Path(last))
        # Windows is asked in the background: a plugged-in token can take a moment.
        self.pool = ThreadPoolExecutor(1)
        self.waiting = self.pool.submit(windows or certificates.windows_list)
        self.pool.shutdown(wait=False)
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.add_windows)
        self.timer.start()
        self.show_password()

    def add_windows(self):
        if not self.waiting.done():
            return
        self.timer.stop()
        try:
            for item in self.waiting.result():
                self.source.addItem(f"{item['name']}  (Windows or token, until {item['expires']})", item)
        except Exception:
            pass        # Certificate files still work without Windows' list.
        self.show_password()

    def show_password(self):
        chosen = self.source.currentData()
        self.form.setRowVisible(self.password, isinstance(chosen, Path))
        self.ok.setEnabled(chosen is not None)
        if chosen is None:
            self.source.setPlaceholderText("Create a certificate or choose a file")

    def add_file(self, path):
        at = self.source.findText(Path(path).name)
        if at < 0:
            self.source.addItem(Path(path).name if Path(path).parent != self.folder else Path(path).stem, Path(path))
            at = self.source.count()-1
        self.source.setCurrentIndex(at)
        self.password.setFocus()

    def create(self):
        dialog = CreateDialog(self, self.folder)
        if dialog.exec():
            self.add_file(dialog.path)
            self.password.setText(dialog.password.text())
        dialog.deleteLater()

    def pick(self):
        path = QFileDialog.getOpenFileName(self, "Choose a certificate", "", "Certificates (*.pfx *.p12)")[0]
        if path:
            self.add_file(path)
            self.win.settings.setValue("certificateFile", path)

    def accept(self):
        chosen = self.source.currentData()
        try:
            self.signer = certificates.from_file(chosen, self.password.text()) if isinstance(chosen, Path) else certificates.windows_signer(chosen)
        except Exception as exc:
            return self.problem(exc)
        super().accept()


LOOKS = {"valid": ("ShieldCheck", "#078167", "#dff4ec"), "unconfirmed": ("Info", "#b45309", "#fdf1dc"),
         "changed": ("Info", "#b45309", "#fdf1dc"), "broken": ("ShieldOff", "#c4202b", "#fde7e8")}


LOOKS["expired"] = LOOKS["future"] = LOOKS["unconfirmed"]


class SignatureBar(QFrame):
    """Says at the top of a signed PDF whether its signatures are valid."""
    def __init__(self, window):
        super().__init__()
        self.win = window
        self.setObjectName("signed")
        row = hbox(self, (16, 5, 10, 5), 9)
        self.mark, self.title, self.text = label(""), label("", 14, INK, 600), label("", 13, MUTED)
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        for item in (self.mark, self.title):
            row.addWidget(item)
        row.addWidget(self.text, 1)
        self.details = button("Details", None, lambda: window.check_signatures(), "Who signed, when, and what the check found", "outline")
        row.addWidget(self.details)
        row.addWidget(button("", "X", self.dismiss, "Hide this bar"))
        self.hide()

    def dismiss(self):
        self.win.current.bar_closed = True
        self.hide()

    def refresh(self):
        session = self.win.current
        results = session.signatures if session else None
        if not session or session.bar_closed or (not results and not session.check_failed):
            self.hide()
            return
        if session.signature_stale:
            result, title = "unconfirmed", "File changed on disk"
            text = "The saved PDF changed or is unavailable. Save edits separately and reopen the file."
        elif session.check_failed:
            result, title = "unconfirmed", "Check incomplete"
            text = "This signature could not be verified. Choose Details to retry."
        else:
            result, title, text = certificates.summary(results)
        if session.doc.dirty and not session.signature_stale:
            if result == "valid":
                result, title = "unconfirmed", "Saved copy verified"
            text += " Your unsaved changes are not included, and saving them over this file breaks the signature."
        glyph, color, back = LOOKS[result]
        self.mark.setPixmap(icon(glyph, theme.color(color), 20).pixmap(20, 20))
        self.title.setText(title)
        self.title.setStyleSheet(f"color:{theme.color(color)};font-size:14px;font-weight:600;background:transparent")
        self.text.setText(text)
        self.text.setToolTip(text)
        self.setAccessibleName(f"{title}. {text}")
        self.setStyleSheet(f"QFrame#signed{{background:{theme.color(back)}}} QLabel{{background:transparent}}")
        self.show()


class TrustDialog(Form):
    """Asks before a signer is trusted from now on."""
    def __init__(self, parent, item):
        super().__init__(parent, "Trust this signer?", f"From now on, files signed by {item['name']} with this certificate show as valid on this computer. "
                         "Anyone can make a certificate with any name. Do this only if the file came straight from the person or from an official website you opened yourself.",
                         "Trust this signer", "ShieldCheck", 540)
        for title, text in (("Name", item["name"]), ("Issued by", "The signer" if item["own"] else item["issuer"]), ("Valid until", f"{item['expires']:%d %b %Y}")):
            self.form.addRow(title, wrapped(text, 14, INK, 600))
        code = wrapped(certificates.fingerprint(item["der"]), 12)
        code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        code.setAccessibleName("Fingerprint")
        self.form.addRow("Fingerprint", code)
        self.form.addRow("", wrapped("To be certain, ask the signer to read their fingerprint to you.", 12))
        self.ok.setDefault(False)
        self.ok.setAutoDefault(False)


def validation_report(name, results, unsaved=False, digest=None):
    """Offline snapshot of the checked bytes, with no private key material."""
    from datetime import datetime
    def plain(value):
        return " ".join(str(value).split())
    lines = ["MH PDF Editor | Signature validation", "File  "+plain(name),
             "Checked  "+datetime.now().astimezone().isoformat(timespec="seconds"),
             "Offline check. Certificate revocation was not checked."]
    if digest:
        lines.append("PDF SHA-256  "+digest)
    if unsaved:
        lines.append("Saved file only. Unsaved changes are excluded.")
    lines.append("Overall result  "+certificates.summary(results)[1])
    for n, item in enumerate(results, 1):
        title, details = certificates.explain(item)
        lines.extend(["", f"Signature {n} of {len(results)}  {title}",
                      "Field  "+plain(item["field"]), "Signer  "+plain(item["name"])])
        if item["der"]:
            lines.append("Certificate SHA-256  "+certificates.fingerprint(item["der"]))
        lines.extend("  "+plain(detail) for detail in details)
    return "\n".join(lines)+"\n"


def check_saved_pdf(path, folder):
    """Read one selected saved file once. Never request or store passwords."""
    import hashlib
    path = Path(path)
    name = " ".join(path.name.split())
    try:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        with pdf.open("pdf", data) as doc:
            if doc.needs_pass:
                return "Password required", "Open this file individually to check it."
            fields = any(widget.field_type == pdf.PDF_WIDGET_TYPE_SIGNATURE and widget.is_signed
                         for page in doc for widget in page.widgets()) if doc.is_form_pdf else False
        results = certificates.check(data, folder=folder)
        if not results:
            return ("Check incomplete" if fields else "No certificate signatures"), "PDF SHA-256  "+digest
        return certificates.summary(results)[1], validation_report(name,results,digest=digest)
    except Exception as exc:
        return "Check incomplete", " ".join(str(exc).split()) or type(exc).__name__


def batch_report(paths, folder, advance=None, run=lambda fn: fn()):
    """A cancelled run returns no report, never a partial success."""
    summary, details = [], []
    for index,path in enumerate(paths,1):
        name = " ".join(Path(path).name.split())
        if advance and not advance(index-1,name):
            return None
        title, report = run(lambda: check_saved_pdf(path,folder))
        line = f"{index}. {name}  |  {title}"
        summary.append(line)
        details.append(line+"\n"+report)
    return "\n".join(["MH PDF Editor | Batch signature validation",
                       f"{len(paths)} saved files. Offline only. Revocation was not checked.",
                       "", *summary, "", "\n\n".join(details)])


class SignaturesDialog(QDialog):
    """Results of checking every signature in a file."""
    def __init__(self, window, name, results, unsaved=False, digest=None):
        super().__init__(window)
        self.win, self.again = window, False
        self.report = validation_report(name, results, unsaved, digest)
        self.report_name = Path(name).stem+" - validation.txt"
        self.setWindowTitle("Signatures")
        self.resize(560, min(230+150*len(results), 640))
        col = vbox(self, (24, 20, 24, 18), 12)
        col.addWidget(label("Signatures", 21, INK, 600))
        text = f"{name} has {len(results)} certificate signature{'s' if len(results) != 1 else ''}."
        if unsaved:
            text += " Your unsaved changes are not included. Saving them over this file would break the signature."
        col.addWidget(wrapped(text))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner.setObjectName("results")
        area.setStyleSheet("QScrollArea, QWidget#results {background:transparent}")
        rows = vbox(inner, (0, 0, 6, 0), 14)
        self.titles, self.choices = [], []
        for item in results:
            result = certificates.verdict(item)
            glyph, color, _ = LOOKS[result]
            title, lines = certificates.explain(item)
            self.titles.append(title)
            row = hbox(gap=13)
            mark = label("")
            mark.setPixmap(icon(glyph, theme.color(color), 26).pixmap(26, 26))
            mark.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            row.addWidget(mark)
            side = vbox(gap=4)
            side.addWidget(wrapped(title, 16, theme.color(color), 600))
            side.addWidget(wrapped("Signed by "+item["name"], 14, INK, 600))
            for line in lines:
                side.addWidget(wrapped(line))
            choice = None
            if item["by"] == "you":
                choice = button("Stop trusting this signer", "ShieldOff", lambda _=False, i=item: self.distrust(i), style="outline")
            elif result == "unconfirmed" and not item["weak"] and not item["by"]:
                choice = button("Trust this signer…", "ShieldCheck", lambda _=False, i=item: self.trust(i), "Show files from this signer as valid from now on", "outline")
            if choice:
                self.choices.append(choice)
                line = hbox()
                line.addWidget(choice)
                line.addStretch()
                side.addLayout(line)
            row.addLayout(side, 1)
            rows.addLayout(row)
            rows.addWidget(rule())
        rows.addStretch()
        area.setWidget(inner)
        col.addWidget(area, 1)
        col.addWidget(wrapped("Checked on this computer without internet, so a certificate cancelled by its issuer can’t be noticed.", 12))
        row = hbox()
        row.addStretch()
        self.batch = button("Check multiple PDFs", None, self.check_batch, style="outline")
        row.addWidget(self.batch)
        self.export = button("Save report", None, self.save_report, style="outline")
        row.addWidget(self.export)
        close = button("Close", None, self.accept, style="primary")
        close.setDefault(True)
        row.addWidget(close)
        col.addLayout(row)

    def check_batch(self):
        from PySide6.QtWidgets import QPlainTextEdit
        paths, _ = QFileDialog.getOpenFileNames(self, "Check saved PDFs", "", "PDF files (*.pdf)")
        if not paths:
            return
        progress = QProgressDialog("Checking signatures", "Cancel", 0, len(paths), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        def advance(index, name):
            progress.setLabelText(f"Checking {index+1} of {len(paths)}")
            progress.setValue(index)
            QApplication.processEvents()
            return not progress.wasCanceled()
        folder = self.win.trusted_folder()
        try:
            text = batch_report(paths, folder, advance,
                                run=lambda fn: patient(fn))
            if text is None or progress.wasCanceled():
                return
        finally:
            progress.close()
            progress.deleteLater()
        dialog = QDialog(self)
        dialog.setWindowTitle("Batch signature validation")
        dialog.resize(740, 510)
        layout = vbox(dialog, (18,18,18,18), 12)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        layout.addWidget(view)
        actions = hbox()
        actions.addStretch()
        actions.addWidget(button("Save report", None,
                                 lambda: self.write_report(dialog, "Signature checks.txt", text), style="outline"))
        actions.addWidget(button("Close", None, dialog.accept, style="primary"))
        layout.addLayout(actions)
        dialog.exec()
        dialog.deleteLater()

    def save_report(self):
        if self.write_report(self,self.report_name,self.report):
            self.export.setText("Report saved")

    @staticmethod
    def write_report(parent, name, text):
        dest, _ = QFileDialog.getSaveFileName(parent, "Save validation report",
                                               name, "Text files (*.txt)")
        if not dest:
            return
        path = Path(dest)
        if not path.suffix:
            path = path.with_suffix(".txt")
        if path.suffix.lower() != ".txt":
            QMessageBox.warning(parent, "Validation report", "Choose a .txt file for the report.")
            return
        try:
            with path.open("x", encoding="utf-8-sig") as report:
                report.write(text)
        except FileExistsError:
            QMessageBox.warning(parent, "Validation report", "Choose a new file name for the report.")
        except OSError as exc:
            QMessageBox.warning(parent, "Validation report", str(exc))
        else:
            return True

    def trust(self, item):
        dialog = TrustDialog(self, item)
        if dialog.exec():
            certificates.remember(self.win.trusted_folder(), item["der"])
            self.again = True
            self.accept()
        dialog.deleteLater()

    def distrust(self, item):
        certificates.forget(self.win.trusted_folder(), item["der"])
        self.again = True
        self.accept()


class Trust:
    """Window commands."""
    checker = None

    def trusted_folder(self):
        return self.data.root/"Trusted signers"

    def stale_signature(self, session):
        """Do not associate a replacement file's verdict with the open page."""
        session.checking = session.signatures = None
        session.check_failed = session.signature_stale = True
        session.bar_closed = False
        if session is self.current:
            self.signature_bar.refresh()
            self.canvas.update()

    def monitor_signatures(self):
        for session in self.sessions:
            if session.signature_names and not session.signature_stale:
                if session.file_stamp() != session.signature_stamp:
                    self.stale_signature(session)
        if not any(s.signature_names for s in self.sessions):
            self.signature_monitor.stop()

    def watch_signatures(self, session=None):
        """Check the signatures of a file beside the window, then show the result."""
        session = session or self.current
        session.checking = None
        session.check_failed = False
        session.signatures, session.signature_names = None, {}
        self.signature_bar.refresh()
        doc = session.doc
        if not (session.path.is_absolute() and session.path.exists()) or doc.pdf.get_sigflags() <= 0:
            return
        names = {w.xref: w.field_name for page in doc.pdf for w in page.widgets() if w.field_type == pdf.PDF_WIDGET_TYPE_SIGNATURE and w.is_signed}
        if not names:
            return
        path, password, folder = session.path, doc.password, self.trusted_folder()
        self.checker = self.checker or ThreadPoolExecutor(1)
        session.signature_names = names
        session.signature_stamp = session.file_stamp()
        expected = session.signed_digest
        if session.signature_stale:
            self.stale_signature(session)
            return
        def check_saved():
            data = path.read_bytes()
            digest = hashlib.sha256(data).digest()
            if expected is not None and digest != expected:
                return None, digest
            return certificates.check(data, password, folder), digest
        session.checking = self.checker.submit(check_saved)
        if not hasattr(self, "signature_monitor"):
            self.signature_monitor = QTimer(self, interval=1000)
            self.signature_monitor.timeout.connect(self.monitor_signatures)
        self.signature_monitor.start()
        if not hasattr(self, "signature_timer"):
            self.signature_timer = QTimer(self, interval=120)
            self.signature_timer.timeout.connect(self.collect_signatures)
        self.signature_timer.start()

    def collect_signatures(self):
        waiting = False
        for session in self.sessions:
            job = session.checking
            if not job:
                continue
            if not job.done():
                waiting = True
                continue
            session.checking = None
            try:
                results, digest = job.result()
                if results is None or session.signature_stamp != session.file_stamp():
                    self.stale_signature(session)
                    continue
                session.signed_digest = digest
                session.signatures = results
                session.check_failed = not bool(session.signatures)
            except Exception:
                session.check_failed = True
                session.signatures = None
            if session is self.current:
                self.signature_bar.refresh()
                self.canvas.update()
        if not waiting:
            self.signature_timer.stop()

    def signature_at(self, xref):
        """What the check found for a signature on the page, or None."""
        session = self.current
        if not session or not session.signatures or session.doc.dirty:
            return None
        name = session.signature_names.get(xref)
        return next((item for item in session.signatures if item["field"] == name), None)

    def file_bytes(self, password):
        """The exact saved file when nothing changed, so earlier signatures stay valid. Otherwise a fresh copy."""
        if self.path.is_absolute() and self.path.exists() and not self.doc.dirty:
            return self.path.read_bytes()
        temp = self.data.root/"Temp"/f"{uuid.uuid4().hex}.pdf"
        temp.parent.mkdir(parents=True, exist_ok=True)
        try:
            write_copy(self.doc.pdf, temp, password)
            return temp.read_bytes()
        finally:
            temp.unlink(missing_ok=True)

    def signed_already(self):
        return any(w.field_type == pdf.PDF_WIDGET_TYPE_SIGNATURE and w.is_signed for page in self.doc.pdf for w in page.widgets()) \
            if self.doc.pdf.is_form_pdf else False

    def sign_certificate(self):
        if not self.canvas.finish_text():
            return False
        choices = QMessageBox.StandardButton
        if self.doc.dirty and self.signed_already() and QMessageBox.question(
                self, "MH PDF Editor", "This PDF is already signed, and you have changed it. The earlier signature will no longer be valid.\n\nSign the changed version anyway?",
                choices.Yes | choices.No, choices.No) != choices.Yes:
            return False
        password = self.doc.password
        if self.doc.dirty and isinstance(password, Password) and password.opening is None:
            password = self.ask_opening(password, self.path)
            if password is None:
                return False
        dialog = CertificateDialog(self, self.data.root/"Certificates")
        try:
            if not dialog.exec():
                return False
            signer, page = dialog.signer, dialog.page.value()-1 if dialog.visible.isChecked() else None
            box = certificates.place(self.doc.pdf[page], dialog.position.currentText()) if page is not None else None
            reason, location, final = dialog.reason.text().strip(), dialog.location.text().strip(), dialog.final.isChecked()
        finally:
            dialog.password.clear()
            dialog.deleteLater()
        path = self.destination(self.path.with_name(self.path.stem+" - signed.pdf"))
        if not path:
            return False
        path = Path(path)
        if any(s.path.is_absolute() and same_file(s.path, path) for s in self.sessions):
            self.error("That file is open in a tab. Choose a different name for the signed copy.")
            return False
        temp = path.with_name(f".{uuid.uuid4().hex}.tmp")
        try:
            data = self.file_bytes(password)
            signed = patient(lambda: certificates.sign(data, signer, page, box, reason, location, password, final))
            if path.exists():
                self.data.backup(path)
            temp.write_bytes(signed)
            os.replace(temp, path)
        except Exception as exc:
            self.error(exc)
            return False
        finally:
            temp.unlink(missing_ok=True)
        certificates.remember(self.trusted_folder(), signer.signing_cert.dump(), mine=True)
        self.start(pdf_open(signed, password), path.resolve(), password=password)
        self.notice("Signed and saved as "+path.name+". Editing it now would break the signature.")
        return True

    def check_signatures(self):
        session = self.current
        session.checking = None
        try:
            stamp = session.file_stamp()
            saved = self.path.is_absolute() and self.path.exists()
            if session.signed_digest and not saved:
                self.stale_signature(session)
                self.notice("The saved PDF is unavailable. Save edits separately.")
                return
            data = self.path.read_bytes() if saved else self.file_bytes(self.doc.password)
            if session.signed_digest and hashlib.sha256(data).digest() != session.signed_digest:
                self.stale_signature(session)
                self.notice("Reopen the changed PDF to verify that version.")
                return
            if not data.lstrip()[:5] == b"%PDF-":
                results = []
            else:
                results = patient(lambda: certificates.check(data, self.doc.password, self.trusted_folder()))
        except Exception as exc:
            if session is self.current and session.signature_names:
                session.signatures = None
                session.check_failed = True
                self.signature_bar.refresh()
                self.canvas.update()
            self.error(f"The signatures could not be checked.\n\n{exc}")
            return
        if session is not self.current:
            return
        if not results and session.signature_names:
            session.signatures = None
            session.check_failed = True
            self.signature_bar.refresh()
            self.notice("The PDF contains signed fields but verification returned no results.")
            return
        if not results:
            self.notice("This PDF has no certificate signatures. Pictures of signatures can’t be checked.")
            return
        if session.file_stamp() != stamp:
            self.stale_signature(session)
            return
        session.signature_stamp = stamp
        session.signature_stale = False
        self.current.checking = None
        self.current.signatures = results
        self.current.check_failed = False
        self.signature_bar.refresh()
        self.canvas.update()
        dialog = SignaturesDialog(self, self.path.name, results, saved and self.doc.dirty,
                                   hashlib.sha256(data).hexdigest())
        dialog.exec()
        again = dialog.again
        dialog.deleteLater()
        if again:
            for session in self.sessions:
                session.bar_closed = False
                self.watch_signatures(session)
            self.check_signatures()

    def compare_files(self):
        from convert import FILTER
        if not self.canvas.finish_text():
            return
        path = QFileDialog.getOpenFileName(self, "Choose the file to compare with", "", FILTER)[0]
        if not path:
            return
        dialog = Form(self, "Compare", f"Changes between {self.path.name} and {Path(path).name} are shown side by side in a new tab.", "Compare", "Files")
        order = QComboBox()
        order.addItems([self.path.name, Path(path).name])
        order.setMinimumHeight(34)
        order.setCurrentIndex(1)
        dialog.form.addRow("Older version", order)
        chosen, older = dialog.exec(), order.currentIndex()
        dialog.deleteLater()
        if chosen:
            self.run_compare(Path(path), older == 1)

    def run_compare(self, path, other_is_old=True):
        import compare
        progress = QProgressDialog("Comparing…", "Cancel", 0, 100, self)
        progress.setWindowTitle("Compare")
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setMinimumDuration(400)
        progress.setAutoReset(False)
        def step(start, share):
            def update(done, total):
                progress.setValue(start+round(share*done/max(total, 1)))
                QApplication.processEvents()
                if progress.wasCanceled():
                    raise InterruptedError
            return update
        other = data = None
        try:
            other, password = self.read_file(path)
            if other is None:
                return False
            pair = [(other, path.name), (self.doc.pdf, self.path.name)]
            if not other_is_old:
                pair.reverse()
            (old, old_name), (new, new_name) = pair
            result = compare.compare(old, new, step(0, 70))
            if result["changed"]:
                data = compare.report(old, new, old_name, new_name, result, step(70, 30))
            private = bool(password or self.doc.password)
        except InterruptedError:
            self.notice("Comparison cancelled.")
            return False
        except Exception as exc:
            self.error(exc)
            return False
        finally:
            progress.close()
            progress.deleteLater()
            if other is not None:
                other.close()
        if data is None:
            text = "No differences found."
            if result["scans"]:
                text += " Pages without selectable text were compared as pictures."
            QMessageBox.information(self, "Compare", text)
            return True
        self.start(pdf.open(stream=data, filetype="pdf"), self.free_name("Comparison"), True)
        self.notice("Red marks the old text and green the new."+(" This report has no password, so take care when you share it." if private else ""))
        return True


def pdf_open(data, password):
    doc = pdf.open(stream=data, filetype="pdf")
    if doc.needs_pass:
        doc.authenticate(str(password or ""))
    return doc
