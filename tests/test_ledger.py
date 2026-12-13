import hashlib
import sys
import json
import subprocess
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes
import io
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cryptography.exceptions import InvalidSignature

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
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
        self.update(self.app, 100)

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

    def test_replacement_digest(self):
        def replaced(number):
            if number == "2.0.0":
                return "candidate", hashlib.sha512(b"replacement").hexdigest()
            return self.checksum(number)
        with patch.dict(self.update.__globals__, checksum=replaced,
                        download=lambda *args: io.BytesIO(b"replacement")):
            self.update(self.app, 200)
            self.update(self.app, self.week+199)
            self.assertEqual(self.image.read_bytes(), b"old")
            self.update(self.app, self.week+200)
            self.assertEqual(self.image.read_bytes(), b"replacement")

    def test_later_release_date(self):
        with patch.dict(self.update.__globals__, release=lambda: ("2.0.0", 300)):
            self.update(self.app, 301)
            self.update(self.app, self.week+299)
            self.assertEqual(self.image.read_bytes(), b"old")
            self.update(self.app, self.week+300)
            self.assertEqual(self.image.read_bytes(), b"new")

    def test_changed_historical_digest(self):
        with patch.dict(self.update.__globals__, release=lambda: ("3.0.0", 200),
                        checksum=lambda number: self.checksum("1.0.0"), download=Mock()) as context:
            self.assertRaises(ValueError, self.update, self.app, self.week+100)
            context["download"].assert_not_called()
            self.assertEqual(self.image.read_bytes(), b"old")
            self.assertIn("1.0.0", self.desktop.read_text())

    def test_running_wallet_records_first_observation(self):
        (Path.home() / ".local/state/cachyos-updates/releases.db").unlink()
        ledger["observe"]("aur/example/example", "2-1", "abc", 1)
        self.update(dict(self.app, running=True), 100)
        self.update(dict(self.app, running=True), self.week+100)
        self.assertEqual(self.image.read_bytes(), b"old")
        self.update(self.app, self.week+101)
        self.assertEqual(self.image.read_bytes(), b"new")

    def test_daily_releases(self):
        def digest(number):
            return number, hashlib.sha512(number.encode()).hexdigest()

        self.image.write_text("1.0.0")
        for day in range(15):
            latest = f"{day+2}.0.0"
            with patch.dict(self.update.__globals__, release=lambda: (latest, 100),
                            checksum=digest, download=lambda url, _: io.BytesIO(url.split("/")[-1].encode())):
                self.update(self.app, 100 + day * 86400)
            expected = f"{max(1, day-5)}.0.0"
            self.assertEqual(self.image.read_text(), expected)
            self.app["current_version"] = expected

    def test_installed_corruption(self):
        self.image.write_bytes(b"bad")
        self.assertRaises(ValueError, self.update, self.app, 101)
        self.assertEqual(self.image.read_bytes(), b"bad")
        self.assertIn("1.0.0", self.desktop.read_text())

    def test_discovery_and_feed(self):
        data = dict(schema_version=1, installed=[dict(name="Other")])
        with patch.object(subprocess, "check_output") as command:
            command.return_value = json.dumps(data)
            self.assertIsNone(ledger["installed"]())
            data["installed"].append(dict(name="Ledger Wallet"))
            command.return_value = json.dumps(data)
            self.assertEqual(ledger["installed"](), data["installed"][-1])
        feed = b"version: 2.0.0\nreleaseDate: '1970-01-01T01:00:01+01:00'"
        with patch.dict(self.update.__globals__, fetch=lambda url: feed):
            self.assertEqual(ledger["release"](), ("2.0.0", 1))

    def test_signed_manifest(self):
        key = ec.generate_private_key(ec.SECP256R1())
        name = "ledger-live-desktop-2.0.0-linux-x86_64.AppImage"
        digest = "a" * 128
        body = f"other  mac.dmg\n{digest}  {name}\n".encode()
        signature = key.sign(body, ec.ECDSA(hashes.SHA256()))
        def fetch(url):
            return signature if url.endswith(".sig") else body
        with patch.dict(self.update.__globals__, KEY=key.public_key(), fetch=fetch):
            self.assertEqual(ledger["checksum"]("2.0.0"), (name, digest))
            body += b"x"
            self.assertRaises(InvalidSignature, ledger["checksum"], "2.0.0")

    def test_reject_invalid_signature(self):
        checksum = ledger["checksum"]
        with patch.dict(checksum.__globals__, fetch=lambda url: b"invalid"):
            self.assertRaises(InvalidSignature, checksum, "2.0.0")
