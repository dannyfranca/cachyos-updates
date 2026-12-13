import hashlib
import io
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature

ledger = runpy.run_path(str(Path(__file__).resolve().parents[1] / "bin/cachyos-ledger"))


class Ledger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.image = home / "AppImages/wallet.appimage"
        self.image.parent.mkdir()
        self.image.write_bytes(b"old")
        self.desktop = home / ".local/share/applications/wallet.desktop"
        self.desktop.parent.mkdir(parents=True)
        self.desktop.write_text(f"TryExec={self.image}\nX-AppImage-Version=1.0.0\n")
        self.app = dict(path=str(self.image), desktop_id=self.desktop.name,
                        running=False, current_version="1.0.0")
        self.update = ledger["update"]
        self.week = ledger["WEEK"]
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch.dict(self.update.__globals__,
                                    installed=lambda: self.app,
                                    release=lambda: ("2.0.0", 100),
                                    download=lambda *args: io.BytesIO(b"new"),
                                    checksum=self.checksum))

    def checksum(self, number):
        content = b"new" if number == "2.0.0" else b"old"
        return "candidate", hashlib.sha512(content).hexdigest()

    def test_age_and_replacement(self):
        self.update(self.app, self.week + 99)
        self.assertEqual(self.image.read_bytes(), b"old")
        self.update(self.app, self.week + 100)
        self.assertEqual(self.image.read_bytes(), b"new")
        self.assertIn("X-AppImage-Version=2.0.0", self.desktop.read_text())
        self.assertTrue(self.image.stat().st_mode & 0o100)

    def test_skip_running_and_downgrade(self):
        self.update(dict(self.app, running=True), self.week + 100)
        with patch.dict(self.update.__globals__, release=lambda: ("0.9.0", 0)):
            self.update(self.app, self.week + 100)
        self.assertEqual(self.image.read_bytes(), b"old")

    def test_app_started_during_download(self):
        with patch.dict(self.update.__globals__, installed=lambda: dict(self.app, running=True)):
            self.update(self.app, self.week + 100)
        self.assertEqual(self.image.read_bytes(), b"old")

    def test_corrupt_download_keeps_original(self):
        with patch.dict(self.update.__globals__, download=lambda *a: io.BytesIO(b"bad")):
            self.assertRaises(ValueError, self.update, self.app, self.week + 100)
        self.assertEqual(self.image.read_bytes(), b"old")
        self.assertIn("X-AppImage-Version=1.0.0", self.desktop.read_text())

    def test_reject_invalid_signature(self):
        checksum = ledger["checksum"]
        with patch.dict(checksum.__globals__, fetch=lambda url: b"invalid"):
            self.assertRaises(InvalidSignature, checksum, "2.0.0")
