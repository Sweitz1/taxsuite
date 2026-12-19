"""Run with:  python3 -m unittest discover -s tests"""
import datetime
import os
import shutil
import ssl
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("TAXSUITE_CONFIG", tempfile.mkdtemp())

from taxsuite import backup, config, extract, family, tls, vault  # noqa: E402

d = datetime.date


class V10Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = config.load_settings
        self.settings = {**config.DEFAULTS, "vault": self.tmp.name, "backup_dir": self.tmp.name + "/bk", "people": []}
        config.load_settings = lambda: dict(self.settings)
        self.old_save = config.save_settings
        config.save_settings = lambda s: self.settings.update(s)

    def tearDown(self):
        config.load_settings = self.old
        config.save_settings = self.old_save
        self.tmp.cleanup()

    def test_auto_backup_keeps_seven_and_never_manual(self):
        vault.init_year(2025)
        backup.paperless_export = lambda: False
        old_status = backup.STATUS
        backup.STATUS = Path(self.tmp.name) / "status.json"
        try:
            manual = backup.create()
            dest = Path(manual["file"]).parent
            for i in range(9):  # fake older automatic backups
                f = dest / f"{backup.AUTO_PREFIX}2020-01-0{i}_0000.tar.gz"
                f.write_bytes(b"x")
                os.utime(f, (1_600_000_000 + i, 1_600_000_000 + i))
            st = backup.auto_backup()
            self.assertTrue(st["ok"])
            self.assertEqual(len(list(dest.glob(backup.AUTO_PREFIX + "*.tar.gz"))), 7)
            self.assertTrue(Path(manual["file"]).exists())
            self.assertTrue(backup.auto_status()["ok"])
        finally:
            backup.STATUS = old_status

    def test_people_and_person_filter(self):
        self.assertEqual(family.set_people("Albert, Mary,, Albert, <b>Joe</b>"), ["Albert", "Mary", "bJoeb"])
        extract.add_by_hand(2025, "Truck expense", "Tires", "900", "Albert")
        extract.add_by_hand(2025, "Farm expense", "Feed", "300", "Mary")
        self.assertEqual([g["total"] for g in extract.income_summary(2025, "deduction", "Mary")], [300.0])
        self.assertEqual(len(extract.income_summary(2025, "deduction")), 2)

    def test_renewals(self):
        self.assertEqual(family.add_renewal("CDL", "", "Albert", "2027-01-05"), "Saved.")
        family.add_renewal("UCR", "", "", "2026-12-01")
        notes = family.renewal_reminders(d(2026, 12, 19))
        self.assertTrue(any("UCR expired" in n for n in notes))
        self.assertTrue(any("CDL (Albert) expires on 2027-01-05, in 17 days" in n for n in notes))
        rid = family.renewals()[0]["id"]
        self.assertEqual(family.renew(rid, "2027-12-01"), "Saved the new date.")

    def test_farm(self):
        self.assertEqual(family.add_farm("2025-01-01", "Livestock", "Angus", "Count correction", "10", "head"), "Saved.")
        family.add_farm("2025-03-01", "Livestock", "Angus", "Born", "4", "head")
        family.add_farm("2025-10-01", "Livestock", "Angus", "Sold", "3", "head", "4,500")
        self.assertEqual(family.add_farm("2025-10-01", "Livestock", "Angus", "Sold", "-3", "head"),
                         "Enter the quantity as a number above zero.")
        inv = family.farm_inventory(2025)[0]
        self.assertEqual((inv["count"], inv["sold"], inv["sales"]), (11.0, 3.0, 4500.0))
        family.save_hobby_year(2024, {"income": "100", "expenses": "50"})
        family.save_hobby_year(2025, {"income": "100", "expenses": "500", "separate_account": "on"})
        self.assertEqual(family.profit_years(2025), {"years": [2024, 2025], "profit": [2024]})

    def test_retention(self):
        vault.init_year(2020)
        r = family.retention(d(2025, 1, 1))[0]
        self.assertEqual((r["three"], r["past_three"], r["past_seven"]), ("2024-04-15", True, False))

    @unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
    def test_tls_certificate(self):
        old = (tls.TLS_DIR, tls.CERT, tls.KEY)
        tls.TLS_DIR = Path(self.tmp.name) / "tls"
        tls.CERT, tls.KEY = tls.TLS_DIR / "c.pem", tls.TLS_DIR / "k.pem"
        try:
            fp = tls.create()
            self.assertEqual(len(fp.split(":")), 32)
            self.assertTrue(tls.enabled())
            ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(tls.CERT, tls.KEY)
            self.assertEqual(oct(tls.KEY.stat().st_mode & 0o777), "0o600")
            tls.disable()
            self.assertFalse(tls.enabled())
            self.assertTrue((tls.TLS_DIR / "c.pem.off").exists())
        finally:
            tls.TLS_DIR, tls.CERT, tls.KEY = old


if __name__ == "__main__":
    unittest.main()
