"""Run with:  python3 -m unittest discover -s tests"""
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import backup, config, extract, insights, vault  # noqa: E402


def reading(box, value):
    return [{"box": box, "label": "x", "value": value, "amount": extract.parse_amount(value), "note": ""}]


class InsightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        config.load_settings = lambda: {**config.DEFAULTS, "vault": self.tmp.name}
        for y in (2024, 2025):
            vault.init_year(y, Path(self.tmp.name))

    def tearDown(self):
        config.load_settings = self.old
        self.tmp.cleanup()

    def test_missing_documents(self):
        extract.add_to_queue(2024, 1, "Acme Corp W-2 2024", "W-2", reading("1", "50,000.00"))
        extract.add_to_queue(2024, 2, "Big Bank 1099-INT 2024", "1099-INT", reading("1", "10.00"))
        extract.add_to_queue(2025, 3, "Acme Corp W-2 (2025)", "W-2", reading("1", "52,000.00"))
        (Path(self.tmp.name) / "2024/04-Bank-Statements/jan.pdf").write_bytes(b"x")
        notes = insights.missing_documents(2025)
        self.assertEqual(len(notes), 2, notes)
        self.assertIn("Big Bank 1099-INT 2024", notes[0])
        self.assertIn("04-Bank-Statements", notes[1])

    def test_compare(self):
        extract.add_to_queue(2024, 1, "Acme W-2", "W-2", reading("1", "40,000.00"))
        extract.add_to_queue(2025, 3, "Acme W-2", "W-2", reading("1", "52,000.00"))
        extract.review(2024, "p1-W-2-1", True)
        extract.review(2025, "p3-W-2-1", True)
        rows = insights.compare(2025, "income")
        self.assertEqual(rows[0]["last"], 40000.0)
        self.assertEqual(rows[0]["this"], 52000.0)
        self.assertEqual(rows[0]["change"], 30)

    def test_mileage(self):
        self.assertEqual(insights.add_trip(2025, "2025-03-14", "Medical", "Clinic", "12.5"), "Trip added.")
        self.assertEqual(insights.add_trip(2025, "2024-03-14", "Medical", "Clinic", "1"), "That date is not in 2025.")
        self.assertEqual(insights.add_trip(2025, "2025-03-15", "Business", "Client", "abc"),
                         "Enter the miles as a number, like 12.5.")
        insights.add_trip(2025, "2025-03-16", "Medical", "Pharmacy", "3")
        self.assertEqual(insights.mileage_totals(2025)["Medical"], 15.5)
        trip_id = insights.load_mileage(2025)[0]["id"]
        self.assertEqual(insights.remove_trip(2025, trip_id), "Trip removed.")
        self.assertEqual(insights.mileage_totals(2025)["Medical"], 3.0)
        self.assertEqual(len(insights.load_mileage(2025)), 2)  # the removed line is kept

    def test_season(self):
        self.assertIn("January 31", insights.season_reminder(datetime.date(2026, 1, 10)))
        self.assertEqual(insights.season_reminder(datetime.date(2026, 7, 1)), "")

    @unittest.skipUnless(shutil.which("gpg"), "gpg not installed")
    def test_encrypted_copy(self):
        src = Path(self.tmp.name) / "b.tar.gz"
        src.write_bytes(b"backup bytes")
        usb = Path(self.tmp.name) / "usb"
        usb.mkdir()
        # A test passphrase through gpg's own options; the real command asks the owner.
        real = subprocess.run
        def fake(cmd, **kw):
            return real([cmd[0], "--batch", "--pinentry-mode", "loopback", "--passphrase", "test", *cmd[1:]], **kw)
        backup.subprocess.run = fake
        try:
            out = backup.encrypt_copy(str(src), str(usb))
        finally:
            backup.subprocess.run = real
        data = real(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "test", "-d", out],
                    capture_output=True).stdout
        self.assertEqual(data, b"backup bytes")
        with self.assertRaises(RuntimeError):
            backup.encrypt_copy(str(src), str(usb))  # never overwrites


if __name__ == "__main__":
    unittest.main()
