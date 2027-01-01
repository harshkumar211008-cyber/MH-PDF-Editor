import hashlib
import json
import unittest
from unittest.mock import patch
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
import updates


class Updates(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.payload = b"generated package"
        self.manifest = json.dumps(dict(version="6.36.0",size=len(self.payload),
                                        sha256=hashlib.sha256(self.payload).hexdigest())).encode()
        self.pub = patch.object(updates,"PUBLIC",self.key.public_key().public_bytes_raw())
        self.pub.start()
        self.addCleanup(self.pub.stop)

    def test_verified_install(self):
        with TemporaryDirectory() as folder, patch.object(updates,"get",side_effect=[
                BytesIO(self.manifest),BytesIO(self.key.sign(self.manifest)),BytesIO(self.payload)]), \
                patch.object(updates,"install") as run:
            self.assertEqual(updates.check("6.35.0",Path(folder)), "6.36.0")
            run.assert_called_once()

    def test_interrupted_download_cleans_up_and_allows_retry(self):
        class Interrupted(BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise ConnectionResetError("simulated disconnect")
                return super().read(4)

        interrupted = Interrupted(self.payload)
        responses = []
        for stream in (interrupted, BytesIO(self.payload)):
            responses.extend([BytesIO(self.manifest), BytesIO(self.key.sign(self.manifest)), stream])
        with TemporaryDirectory() as folder, patch.object(updates, "get", side_effect=responses), \
                patch.object(updates, "install") as install:
            root = Path(folder)
            sentinel = root/"keep.txt"
            sentinel.write_bytes(b"unrelated fixture")
            with self.assertRaises(ConnectionResetError):
                updates.check("6.35.0", root)
            self.assertTrue(interrupted.closed)
            install.assert_not_called()
            self.assertEqual(list(root.iterdir()), [sentinel])

            install.side_effect = lambda path: self.assertEqual(path.read_bytes(), self.payload)
            self.assertEqual(updates.check("6.35.0", root), "6.36.0")
            install.assert_called_once()
            self.assertEqual(list(root.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_bytes(), b"unrelated fixture")

    def test_home_button(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from main import Window,application
        app = application()
        win = Window()
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        win.show()
        try:
            with patch.object(updates,"check",return_value="6.36.0") as check:
                win.home.updates.click()
                for _ in range(40):
                    QTest.qWait(50)
                    if not win.checking:
                        break
                check.assert_called_once()
                self.assertIn("6.36.0",win.home.updates.text())
                self.assertFalse(win.home.updates.isEnabled())
                app.processEvents()
        finally:
            win.close()

    def test_wrong_key(self):
        with self.assertRaises(InvalidSignature):
            updates.verify(self.manifest,Ed25519PrivateKey.generate().sign(self.manifest))

    def test_no_downgrade(self):
        for current in ("6.36.0","6.100.0"):
            with patch.object(updates,"get",side_effect=[BytesIO(self.manifest),BytesIO(self.key.sign(self.manifest))]):
                self.assertIsNone(updates.check(current,None))

    def test_tampering(self):
        for bad in (b"",b"x"*len(self.payload),self.payload+b"x"):
            with TemporaryDirectory() as folder, patch.object(updates,"get",side_effect=[
                    BytesIO(self.manifest),BytesIO(self.key.sign(self.manifest)),BytesIO(bad)]), \
                    patch.object(updates,"install") as run:
                with self.assertRaises(ValueError):
                    updates.check("6.35.0",Path(folder))
                run.assert_not_called()

    def test_untrusted_version(self):
        data = self.manifest.replace(b"6.36.0",b"../bad")
        with self.assertRaises(ValueError):
            updates.verify(data,self.key.sign(data))


if __name__ == "__main__":
    unittest.main()
